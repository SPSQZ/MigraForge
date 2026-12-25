from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from ..shared.schemas import EquivalenceCheck, FailedTest, FinalValidationStatus, TestCaseSpec, ValidationResult
from .comparator import check_equivalence

_BASELINE_RUNNER = """
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("baseline_module", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
fn = getattr(mod, sys.argv[2])
args = json.loads(sys.argv[3])
print(json.dumps({"result": fn(*args)}))
"""


class FunctionalTester:
    """Compares migrated target output against the original Python baseline."""

    def __init__(self, timeout_s: float = 30.0, float_tolerance: float | None = 1e-6) -> None:
        self.timeout_s = timeout_s
        self.float_tolerance = float_tolerance

    def baseline_output(self, module_path: Path, fn_name: str, args: list, cwd: Path | None = None) -> tuple[bool, object, str]:
        try:
            proc = subprocess.run(
                [sys.executable, "-c", _BASELINE_RUNNER, str(module_path), fn_name, json.dumps(args)],
                cwd=str(cwd or module_path.parent),
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
            )
        except subprocess.TimeoutExpired:
            return False, None, "baseline execution timed out"
        if proc.returncode != 0:
            return False, None, f"baseline error: {proc.stderr.strip()[-2000:]}"
        try:
            return True, json.loads(proc.stdout.strip().splitlines()[-1]).get("result"), ""
        except Exception as exc:
            return False, None, f"baseline output parse error: {exc}"

    def target_output(self, binary: Path, fn_name: str, args: list) -> tuple[bool, object, str]:
        payload = json.dumps({"fn": fn_name, "args": args}) + "\n"
        try:
            proc = subprocess.run(
                [str(binary)],
                input=payload,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
            )
        except subprocess.TimeoutExpired:
            return False, None, "target execution timed out"
        if proc.returncode != 0:
            return False, None, f"target process error (rc={proc.returncode}): {proc.stderr.strip()[-2000:]}"
        lines = [l for l in proc.stdout.strip().splitlines() if l.strip()]
        if not lines:
            return False, None, "target produced no output"
        try:
            data = json.loads(lines[-1])
        except json.JSONDecodeError as exc:
            return False, None, f"target output is not JSON: {lines[-1]!r} ({exc})"
        if "error" in data:
            return False, None, str(data["error"])
        return True, data.get("result"), ""

    def run(
        self,
        tests: list[TestCaseSpec],
        target_binary: Path | str,
        target: str,
        baseline_module: Path | str | None = None,
        tolerance: float | None = None,
    ) -> ValidationResult:
        tol = self.float_tolerance if tolerance is None else tolerance
        result = ValidationResult(target=target, build_success=True, tests_total=len(tests))
        binary = Path(target_binary)
        module = Path(baseline_module) if baseline_module else None
        for test in tests:
            fn_name = test.entrypoint or (test.name or "").split("(")[0]
            args = list(test.inputs.values())
            expected: object = test.expected_output
            if module is not None and fn_name:
                ok, expected, err = self.baseline_output(module, fn_name, args, cwd=module.parent)
                if not ok:
                    result.failed_tests.append(FailedTest(test_id=test.id, name=test.name, error=err))
                    result.output_equivalence.append(EquivalenceCheck(test_id=test.id, error=err))
                    continue
            ok, actual, err = self.target_output(binary, fn_name, args)
            if not ok:
                result.failed_tests.append(FailedTest(test_id=test.id, name=test.name, expected=expected, error=err))
                result.output_equivalence.append(EquivalenceCheck(test_id=test.id, expected=expected, error=err))
                continue
            eq = check_equivalence(test.id, expected, actual, tol)
            result.output_equivalence.append(eq)
            if eq.match:
                result.tests_passed += 1
            else:
                result.tests_failed += 1
                result.failed_tests.append(
                    FailedTest(test_id=test.id, name=test.name, expected=expected, actual=actual, error=eq.error)
                )
        if result.tests_total > 0 and result.tests_failed == 0:
            result.final_status = FinalValidationStatus.PASSED
        elif result.tests_passed > 0:
            result.final_status = FinalValidationStatus.PARTIAL
        else:
            result.final_status = FinalValidationStatus.FAILED
        return result
