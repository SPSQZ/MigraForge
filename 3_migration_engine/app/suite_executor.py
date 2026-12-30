"""Build and execute a compatibility suite inside an isolated Docker worker."""

from __future__ import annotations

import json
import re
import shlex
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .candidate_generator import write_candidate
from .config import Settings, get_settings
from .handoff_schemas import RunnerRequest, RunnerResponse, SuiteCase, SuiteDefinition
from .sandbox import DockerSandbox, WorkspaceManager

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
SCORE_REPO = FIXTURES_DIR / "score_repo"

_BUILD_COMMANDS: dict[str, list[str]] = {
    "python": [],
    "rust": ["cargo", "build", "--release", "--offline"],
    "go": ["go", "build", "-buildvcs=false", "-o", "bin/migrated", "./..."],
}

_RUN_COMMANDS: dict[str, str] = {
    "python": "python driver.py",
    "rust": "./target/release/migrated_component",
    "go": "./bin/migrated",
}


def _safe_suite_name(suite_id: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in suite_id).replace("-", "_")


def registered_suites_dir(artifacts_dir: Path) -> Path:
    return artifacts_dir / "suites"


def register_suite(suite: SuiteDefinition, artifacts_dir: Path) -> Path:
    dest = registered_suites_dir(artifacts_dir)
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"{_safe_suite_name(suite.suite_id)}.json"
    path.write_text(suite.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_suite(suite_id: str, *, artifacts_dir: Path | None = None) -> SuiteDefinition:
    name = _safe_suite_name(suite_id)
    candidates = []
    if artifacts_dir is not None:
        candidates.append(registered_suites_dir(artifacts_dir) / f"{name}.json")
    candidates.append(FIXTURES_DIR / f"{name}.json")
    for path in candidates:
        if path.is_file():
            return SuiteDefinition.model_validate_json(path.read_text(encoding="utf-8"))
    raise ValueError(f"unknown suite: {suite_id}")


def _case_payload(suite: SuiteDefinition, case: SuiteCase) -> str:
    keys = suite.arg_order or list(case.inputs)
    missing = [k for k in keys if k not in case.inputs]
    if missing:
        raise ValueError(f"case {case.case_id} missing inputs: {', '.join(missing)}")
    return json.dumps({"fn": suite.fn, "args": [case.inputs[k] for k in keys]})


def _suite_script(suite: SuiteDefinition, target: str, warmup: int, repetitions: int) -> str:
    run_cmd = _RUN_COMMANDS[target]
    lines = [
        "#!/bin/sh",
        "set -u",
        "cd /workspace",
        "cpu_before=$(grep '^usage_usec' /sys/fs/cgroup/cpu.stat 2>/dev/null | cut -d' ' -f2)",
        "t0=$(date +%s%N)",
    ]
    ordered_cases = list(suite.cases) * (warmup + repetitions)
    for idx, case in enumerate(ordered_cases):
        payload = _case_payload(suite, case)
        tag = f"{case.case_id}#{idx}"
        lines.extend(
            [
                f"payload={shlex.quote(payload)}",
                "start=$(date +%s%N)",
                f"out=$(printf '%s\\n' \"$payload\" | {run_cmd} 2>case_err.txt)",
                "rc=$?",
                "end=$(date +%s%N)",
                "printf 'CASE:%s:%s:rc=%s\\n' '" + tag + "' \"$out\" \"$rc\"",
                "printf 'TIME:%s:%s\\n' '" + tag + "' \"$(( (end - start) / 1000000 ))\"",
            ]
        )
    lines.extend(
        [
            "t1=$(date +%s%N)",
            "cpu_after=$(grep '^usage_usec' /sys/fs/cgroup/cpu.stat 2>/dev/null | cut -d' ' -f2)",
            "peak=$(cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo 0)",
            "peak_tenths=$((peak / 104858))",
            "printf 'PEAK_MB:%d.%d\\n' $((peak_tenths / 10)) $((peak_tenths % 10))",
            "elapsed_ns=$((t1 - t0))",
            "if [ -n \"${cpu_after:-}\" ] && [ \"$elapsed_ns\" -gt 0 ]; then",
            "  cpu_tenths=$(( (cpu_after - cpu_before) * 1000000 / elapsed_ns ))",
            "  printf 'CPU_PCT:%d.%d\\n' $((cpu_tenths / 10)) $((cpu_tenths % 10))",
            "else",
            "  printf 'CPU_PCT:\\n'",
            "fi",
        ]
    )
    return "\n".join(lines) + "\n"


@dataclass
class SuiteRun:
    """Parsed measurements from one isolated suite execution."""

    build_ok: bool
    build_log: str
    passed: int
    total: int
    failed_cases: list[str] = field(default_factory=list)
    case_timings: dict[str, list[float]] = field(default_factory=dict)
    peak_ram_mb: float | None = None
    cpu_pct: float | None = None
    run_log: str = ""
    build_time_ms: float = 0.0


def _parse_result(stdout: str, suite: SuiteDefinition, warmup: int, repetitions: int) -> tuple[dict, dict, float | None, float | None]:
    case_results: dict[str, list[tuple[str, int]]] = {c.case_id: [] for c in suite.cases}
    timings: dict[str, list[float]] = {c.case_id: [] for c in suite.cases}
    peak: float | None = None
    cpu: float | None = None
    case_re = re.compile(r"^CASE:([^#]+)#(\d+):(.*):rc=(\d+)$")
    time_re = re.compile(r"^TIME:([^#]+)#(\d+):(\d+)$")
    for line in stdout.splitlines():
        match = case_re.match(line)
        if match:
            case_id, idx_s, out, rc_s = match.groups()
            if int(idx_s) >= len(suite.cases) * warmup:
                case_results.setdefault(case_id, []).append((out, int(rc_s)))
            continue
        match = time_re.match(line)
        if match:
            case_id, idx_s, ms = match.groups()
            if int(idx_s) >= len(suite.cases) * warmup:
                timings.setdefault(case_id, []).append(float(ms))
            continue
        if line.startswith("PEAK_MB:"):
            value = line.split(":", 1)[1].strip()
            peak = float(value) if value else None
        elif line.startswith("CPU_PCT:"):
            value = line.split(":", 1)[1].strip()
            cpu = float(value) if value else None
    return case_results, timings, peak, cpu


def _check_case(out: str, rc: int, expected: float | dict[str, str], tolerance: float) -> bool:
    if rc != 0:
        return False
    try:
        data = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return False
    if isinstance(expected, dict) and "error" in expected:
        err = str(data.get("error", ""))
        return expected["error"] in err
    if "error" in data:
        return False
    value = data.get("result")
    if not isinstance(value, (int, float)):
        return False
    return abs(float(value) - float(expected)) <= tolerance


def execute_suite(
    target: str,
    package: str | None,
    suite: SuiteDefinition,
    guard_lengths: bool = False,
    warmup: int = 0,
    repetitions: int = 1,
    timeout_s: float = 10,
    settings: Settings | None = None,
    sandbox: DockerSandbox | None = None,
    workspace_manager: WorkspaceManager | None = None,
    experiment_id: str | None = None,
    keep_workspace: Path | None = None,
    source_dir: Path | None = None,
    candidate_writer: Callable[..., list[Path]] | None = None,
) -> SuiteRun:
    """Run build + all suite cases for one selected scope in an isolated Docker worker."""
    cfg = settings or get_settings()
    ws = workspace_manager or WorkspaceManager(cfg)
    sb = sandbox or DockerSandbox(cfg)
    eid = experiment_id or f"compat-{uuid.uuid4().hex[:10]}"
    workspace = ws.create(eid, target, str(source_dir or SCORE_REPO))
    try:
        writer = candidate_writer or write_candidate
        writer(workspace, target, package, guard_lengths=guard_lengths, suite=suite)
        build_cmd = _BUILD_COMMANDS[target]
        build_log = ""
        build_time_ms = 0.0
        if build_cmd:
            build = sb.run(workspace, build_cmd, language=target, timeout_s=timeout_s, network=False)
            build_log = (build.stdout + "\n" + build.stderr).strip()
            build_time_ms = round(build.duration_s * 1000.0, 2)
            if build.returncode != 0:
                return SuiteRun(False, build_log, 0, len(suite.cases), build_time_ms=build_time_ms)
        script = _suite_script(suite, target, warmup, repetitions)
        (workspace / "run_suite.sh").write_text(script, encoding="utf-8", newline="\n")
        result = sb.run(workspace, ["/bin/sh", "run_suite.sh"], language=target, timeout_s=timeout_s, network=False)
        run_log = (result.stdout + "\n" + result.stderr).strip()
        case_results, timings, peak, cpu = _parse_result(result.stdout, suite, warmup, repetitions)
        failed: list[str] = []
        passed = 0
        for case in suite.cases:
            outcomes = case_results.get(case.case_id, [])
            if outcomes and all(
                _check_case(out, rc, case.expected, suite.tolerance) for out, rc in outcomes
            ):
                passed += 1
            else:
                failed.append(case.case_id)
        return SuiteRun(
            build_ok=True,
            build_log=build_log,
            passed=passed,
            total=len(suite.cases),
            failed_cases=failed,
            case_timings=timings,
            peak_ram_mb=peak,
            cpu_pct=cpu,
            run_log=run_log,
            build_time_ms=build_time_ms,
        )
    finally:
        if keep_workspace is None:
            ws.cleanup_target(eid, target)
        else:
            keep_workspace.parent.mkdir(parents=True, exist_ok=True)
            if keep_workspace.exists():
                shutil.rmtree(keep_workspace, ignore_errors=True)
            shutil.copytree(workspace, keep_workspace, ignore=shutil.ignore_patterns("case_err.txt", ".gocache", ".go"))
            ws.cleanup_target(eid, target)


class CompatibilityRunner:
    """Internal compatibility runner called by Member 2."""

    def __init__(
        self,
        settings: Settings | None = None,
        sandbox: DockerSandbox | None = None,
        workspace_manager: WorkspaceManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.sandbox = sandbox or DockerSandbox(self.settings)
        self.workspaces = workspace_manager or WorkspaceManager(self.settings)

    def run(self, request: RunnerRequest) -> RunnerResponse:
        suite = request.suite or load_suite(request.suite_id, artifacts_dir=self.settings.artifacts_dir)
        outcome = execute_suite(
            request.target,
            request.package,
            suite,
            guard_lengths=request.guard_lengths,
            timeout_s=request.timeout_s,
            settings=self.settings,
            sandbox=self.sandbox,
            workspace_manager=self.workspaces,
        )
        status = "passed" if outcome.passed == outcome.total else ("error" if not outcome.build_ok else "failed")
        return RunnerResponse(
            suite_id=suite.suite_id,
            status=status,
            passed=outcome.passed,
            total=outcome.total,
            failed_cases=outcome.failed_cases,
        )
