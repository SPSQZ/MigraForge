"""M3 orchestration for the TEAM_HANDOFF.md experiment contract."""

from __future__ import annotations

import json
import os
import re
import threading
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

from .config import Settings, get_settings
from .handoff_schemas import (
    ExperimentAccepted,
    ExperimentRequest,
    MappingStatus,
    ProgressEvent,
    StoredRunResult,
    TargetResult,
)
from .handoff_store import HandoffStore
from .suite_executor import SCORE_REPO, execute_suite, load_suite

_TARGETS = ("python", "rust", "go")
_DEFAULT_PACKAGES = {"python": "numpy", "rust": "ndarray", "go": "gonum.org/v1/gonum"}
_VERSIONS = {
    "python": "python 3.12 / numpy 2.2.6",
    "rust": "rustc 1.83 / ndarray 0.16.1",
    "go": "go 1.23 / gonum v0.15.0",
}


_SECRET_RE = re.compile(
    r"(?i)("
    r"\b(?:api[_-]?key|secret|token|password|credential)s?\s*[:=]\s*['\"]?\S+"
    r"|bearer\s+[A-Za-z0-9._\-]{8,}"
    r"|\bsk-[A-Za-z0-9_\-]{12,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{16,}"
    r"|\bAKIA[0-9A-Z]{16}"
    r")"
)


def _safe_message(message: str) -> str:
    cleaned = message.replace(str(Path.home()), "~")
    if _SECRET_RE.search(cleaned):
        return "[redacted: credential-like content omitted]"
    return cleaned[:600]


class HandoffEngine:
    """Runs, stores, and exports experiments for M2 and M4."""

    def __init__(self, store: HandoffStore, settings: Settings | None = None) -> None:
        self.store = store
        self.settings = settings or get_settings()
        self.m2_base_url = os.getenv("M2_BASE_URL", "http://127.0.0.1:8002").rstrip("/")
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="m3-run")
        self._futures: dict[str, Any] = {}

    def _event(
        self,
        run_id: str,
        target: str,
        stage: str,
        attempt: int,
        status: str,
        message: str,
    ) -> None:
        self.store.emit_event(
            ProgressEvent(
                run_id=run_id,
                target=target,
                stage=stage,
                attempt=attempt,
                status=status,
                message=_safe_message(message),
            )
        )

    def _fetch_mappings(self, mapping_ids: list[str]) -> list[MappingStatus]:
        statuses: list[MappingStatus] = []
        for mid in mapping_ids:
            try:
                resp = httpx.get(f"{self.m2_base_url}/dependencies/{mid}", timeout=2.0)
                resp.raise_for_status()
                payload = resp.json()
                target = str(payload.get("target", "unknown"))
                statuses.append(
                    MappingStatus(
                        mapping_id=mid,
                        target=target,
                        package=payload.get("package"),
                        compatibility=str(payload.get("compatibility", "unverified")),
                    )
                )
            except Exception as exc:
                statuses.append(MappingStatus(mapping_id=mid, target="unknown", error=_safe_message(str(exc))))
        return statuses

    def start(self, request: ExperimentRequest) -> ExperimentAccepted:
        run_id = request.run_id or f"run-{uuid.uuid4().hex[:12]}"
        source = "synthetic" if request.source == "synthetic" or load_suite("dot-v1").source == "synthetic" else "live"
        self.store.create_run(run_id, request.scope_id, source)
        future = self._executor.submit(self._execute, run_id, request.model_copy(update={"source": source}))
        self._futures[run_id] = future
        return ExperimentAccepted(run_id=run_id, source=source)

    def _execute(self, run_id: str, request: ExperimentRequest) -> None:
        suite = load_suite("dot-v1")
        detail: dict[str, Any] = {
            "schema_version": 1,
            "run_id": run_id,
            "scope_id": request.scope_id,
            "source": request.source,
            "workload_id": suite.workload_id,
            "suite_id": suite.suite_id,
            "expected_tests": suite.expected_tests,
            "tolerance": suite.tolerance,
            "error_mapping": suite.error_mapping,
            "versions": _VERSIONS,
            "limits": {
                "memory_mb": self.settings.sandbox_memory_mb,
                "cpus": self.settings.sandbox_cpus,
                "pids_limit": self.settings.sandbox_pids_limit,
                "network": "none for build and execution",
                "timeout_s": request.timeout_s,
            },
            "warmup": request.warmup,
            "repetitions": request.repetitions,
            "timing_scope": "end-to-end JSON-lines subprocess bridge inside isolated Docker worker; build_time_ms excluded",
            "build_time_ms": {},
            "repair_attempts": {},
            "mappings": [],
            "status": "running",
        }
        results: list[TargetResult] = []
        try:
            self._event(run_id, "all", "mapping", 0, "running", "fetching M2 dependency mappings")
            mappings = self._fetch_mappings(request.mapping_ids)
            detail["mappings"] = [m.model_dump() for m in mappings]
            self._event(
                run_id,
                "all",
                "mapping",
                0,
                "passed" if all(not m.error for m in mappings) else "skipped",
                f"resolved {len(mappings)} mapping(s); unverified when M2 is unavailable",
            )

            map_by_target = {m.target: m.package for m in mappings if m.target in _TARGETS and m.package}
            export_root = self.settings.artifacts_dir.resolve() / run_id
            export_root.mkdir(parents=True, exist_ok=True)
            baseline_ok = True

            for target in _TARGETS:
                package = map_by_target.get(target, _DEFAULT_PACKAGES[target])
                attempts = 0
                self._event(run_id, target, "build", attempts, "running", f"building {target} candidate with {package}")
                outcome = execute_suite(
                    target,
                    package,
                    suite,
                    guard_lengths=False,
                    warmup=request.warmup,
                    repetitions=request.repetitions,
                    timeout_s=request.timeout_s,
                    settings=self.settings,
                    experiment_id=f"{run_id}-{target}-a{attempts}",
                    keep_workspace=export_root / f"{target}-a{attempts}",
                )
                detail["build_time_ms"][target] = round(outcome.build_time_ms, 2)

                while not outcome.build_ok or outcome.failed_cases:
                    if attempts >= request.repair_budget or (target == "python" and attempts >= 1):
                        break
                    attempts += 1
                    self._event(
                        run_id,
                        target,
                        "repair",
                        attempts,
                        "running",
                        f"applying bounded repair {attempts}/{request.repair_budget} for {', '.join(outcome.failed_cases) or 'build failure'}",
                    )
                    outcome = execute_suite(
                        target,
                        package,
                        suite,
                        guard_lengths=True,
                        warmup=request.warmup,
                        repetitions=request.repetitions,
                        timeout_s=request.timeout_s,
                        settings=self.settings,
                        experiment_id=f"{run_id}-{target}-a{attempts}",
                        keep_workspace=export_root / f"{target}-a{attempts}",
                    )
                    detail["build_time_ms"][target] = round(
                        detail["build_time_ms"][target] + outcome.build_time_ms, 2
                    )
                detail["repair_attempts"][target] = attempts
                passed = outcome.build_ok and outcome.passed == outcome.total
                self._event(
                    run_id,
                    target,
                    "validation",
                    attempts,
                    "passed" if passed else "failed",
                    f"{outcome.passed}/{outcome.total} cases passed" + (f"; unresolved: {', '.join(outcome.failed_cases)}" if outcome.failed_cases else ""),
                )
                timings: list[float] = []
                peak: float | None = None
                cpu: float | None = None
                if passed:
                    self._event(run_id, target, "benchmark", attempts, "running", "collecting measured timings")
                    for case in suite.cases:
                        timings.extend(outcome.case_timings.get(case.case_id, []))
                    peak = outcome.peak_ram_mb
                    cpu = outcome.cpu_pct
                    self._event(run_id, target, "benchmark", attempts, "passed", f"{len(timings)} measured timing sample(s)")
                elif target == "python":
                    baseline_ok = False

                results.append(
                    TargetResult(
                        target=target,
                        build_ok=outcome.build_ok,
                        passed=outcome.passed,
                        total=outcome.total,
                        runtime_ms=timings,
                        peak_ram_mb=peak,
                        cpu_pct=cpu,
                    )
                )
                (export_root / f"{target}-build.log").write_text(outcome.build_log)
                (export_root / f"{target}-run.log").write_text(outcome.run_log)

            detail["baseline_ok"] = baseline_ok
            detail["status"] = "completed" if baseline_ok else "blocked_baseline_failed"
            self._event(
                run_id,
                "all",
                "export",
                0,
                "passed",
                "exported migrated code, logs, and patch" if baseline_ok else "baseline failed; M2 must block comparison",
            )
            self._write_export_zip(export_root)
            self._event(run_id, "all", "done", 0, "passed" if baseline_ok else "failed", "run stored")
            self.store.save_run(
                StoredRunResult(
                    source=request.source,
                    run_id=run_id,
                    scope_id=request.scope_id,
                    workload_id=suite.workload_id,
                    expected_tests=suite.expected_tests,
                    results=results,
                ),
                detail,
                status="completed",
            )
        except Exception as exc:
            detail["status"] = "failed"
            detail["error"] = _safe_message(str(exc))
            self._event(run_id, "all", "error", 0, "failed", _safe_message(str(exc)))
            self.store.set_status(run_id, "failed")
            self.store.save_run(
                StoredRunResult(
                    source=request.source,
                    run_id=run_id,
                    scope_id=request.scope_id,
                    workload_id=suite.workload_id,
                    expected_tests=suite.expected_tests,
                    results=results,
                ),
                detail,
                status="failed",
            )

    def _write_export_zip(self, export_root: Path) -> None:
        zip_path = export_root / "export.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(export_root.rglob("*")):
                if path.is_file() and path != zip_path:
                    archive.write(path, path.relative_to(export_root))
