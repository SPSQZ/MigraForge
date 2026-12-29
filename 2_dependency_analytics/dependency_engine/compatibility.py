"""Compatibility analysis and pluggable sandbox test runner for candidate libraries."""

from __future__ import annotations

from typing import Protocol

import httpx

from schemas import (
    CompatibilityResult,
    CompatibilityTestRequest,
    CompatibilityTestResponse,
    DependencyCandidate,
    Verification,
)

# Common cross-ecosystem operation synonyms so static coverage isn't overly brittle.
OPERATION_SYNONYMS: dict[str, set[str]] = {
    "dropna": {"drop_nulls", "drop_nans", "dropna"},
    "groupby": {"group_by", "groupby"},
    "sort_values": {"sort", "sort_by", "arrange", "sort_values"},
    "merge": {"join", "merge"},
    "raise_for_status": {"error_for_status", "raise_for_status", "status_code"},
    "to_dict": {"to_records", "maps", "to_dict"},
    "to_list": {"to_vec", "to_slice", "to_list", "tolist"},
    "convert": {"to_rgb8", "to_rgba8", "convert"},
    "safe_load": {"from_str", "from_reader", "unmarshal", "safe_load", "load"},
    "safe_dump": {"to_string", "marshal", "safe_dump", "dump"},
}


class SandboxRunner(Protocol):
    """Interface for Member 3's reusable sandbox compatibility runner."""

    def run(self, request: CompatibilityTestRequest) -> CompatibilityTestResponse: ...


class MockSandboxRunner:
    """Deterministic dev/offline adapter used until Member 3's sandbox endpoint is wired."""

    def __init__(self, coverage_lookup: dict[tuple[str, str], float] | None = None) -> None:
        self._coverage_lookup = coverage_lookup or {}

    def run(self, request: CompatibilityTestRequest) -> CompatibilityTestResponse:
        ops = request.required_operations
        tests_run = max(len(ops), 1)
        cov = self._coverage_lookup.get(
            (request.source_package.lower(), request.candidate_package.lower()),
            70.0,
        )
        tests_passed = round(tests_run * (cov / 100.0))
        tests_passed = max(0, min(tests_run, tests_passed))
        passed = tests_passed == tests_run
        return CompatibilityTestResponse(
            passed=passed,
            tests_run=tests_run,
            tests_passed=tests_passed,
            stdout=f"[mock sandbox] simulated {tests_passed}/{tests_run} compatibility checks.",
            stderr="" if passed else "[mock sandbox] some required operations lack coverage.",
            exit_code=0 if passed else 1,
            duration_ms=25.0,
            mode="mock",
            notes=[
                "Simulated via MockSandboxRunner; wire HttpSandboxRunner to Member 3 for live execution."
            ],
        )


class HttpSandboxRunner:
    """Adapter that calls Member 3's reusable sandbox compatibility-test endpoint."""

    def __init__(self, base_url: str, timeout: float = 45.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def run(self, request: CompatibilityTestRequest) -> CompatibilityTestResponse:
        payload = request.model_dump()
        # dot-v1 is the team's four-case vector suite. Never use it to certify
        # mappings that also require other operations.
        dot_suite = request.source_package == "numpy" and request.required_operations == ["dot"]
        if dot_suite:
            url = f"{self.base_url}/runner/compatibility"
            payload = {
                "target": request.target_language,
                "package": request.module_path or request.candidate_package,
                "suite_id": "dot-v1",
                "timeout_s": min(10, request.timeout_seconds),
            }
        else:
            url = f"{self.base_url}/sandbox/compatibility-test"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                body = resp.json()
                if not isinstance(body, dict):
                    raise TypeError("Expected sandbox result object.")
                if "status" in body:
                    if not dot_suite or body.get("suite_id") != "dot-v1":
                        raise ValueError("Unknown compatibility suite.")
                    if body["status"] not in ("passed", "failed"):
                        raise ValueError("Sandbox result is not final.")
                    body = dict(
                        body,
                        passed=body["status"] == "passed" and not body.get("failed_cases"),
                        tests_run=body.get("total"),
                        tests_passed=body.get("passed"),
                    )
                body.setdefault("mode", "sandbox")
                result = CompatibilityTestResponse.model_validate(body)
                if dot_suite and result.tests_run != 4:
                    raise ValueError("Incomplete dot-v1 result.")
                return result
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            return CompatibilityTestResponse(
                passed=False,
                tests_run=0,
                tests_passed=0,
                stderr=f"No valid sandbox result: {exc}",
                exit_code=-1,
                mode="sandbox",
                notes=["Member 3 did not return valid compatibility evidence."],
            )


def _operation_supported(required_op: str, supported_set: set[str]) -> bool:
    op = required_op.strip().lower()
    if op in supported_set:
        return True
    for key, synonyms in OPERATION_SYNONYMS.items():
        if (op == key or op in synonyms) and supported_set & synonyms:
            return True
    return False


def evaluate_compatibility(
    candidate: DependencyCandidate,
    required_operations: list[str],
    *,
    sandbox_runner: SandboxRunner | None = None,
) -> CompatibilityResult:
    """Evaluate static operation coverage and optionally run compatibility tests."""
    supported = {op.strip().lower() for op in candidate.supported_operations}
    cleaned_req = [op.strip() for op in required_operations if op.strip()]
    # Deduplicate preserving order.
    dedup_req = list(dict.fromkeys(cleaned_req))

    covered: list[str] = []
    missing: list[str] = []
    notes: list[str] = []

    if not dedup_req:
        coverage_pct = 75.0 if supported else 50.0
        notes.append("No specific method calls were extracted; coverage is a baseline estimate only.")
    elif not supported:
        missing = list(dedup_req)
        coverage_pct = 0.0
        notes.append(
            "No capability metadata available for this auto-discovered candidate; manual review required."
        )
    else:
        for op in dedup_req:
            if _operation_supported(op, supported):
                covered.append(op)
            else:
                missing.append(op)
        coverage_pct = round((len(covered) / len(dedup_req)) * 100.0, 2)
        if missing:
            notes.append(f"Missing or unmapped operations: {', '.join(missing)}.")

    test_mode: str = "static_only"
    tests_run = 0
    tests_passed = 0
    test_pass_rate: float | None = None
    verification: Verification = "unverified"
    failed_cases: list[str] = []

    if sandbox_runner is not None:
        if isinstance(sandbox_runner, MockSandboxRunner):
            sandbox_runner._coverage_lookup[
                (candidate.source_package.lower(), candidate.name.lower())
            ] = coverage_pct
        resp = sandbox_runner.run(
            CompatibilityTestRequest(
                source_package=candidate.source_package,
                candidate_package=candidate.name,
                target_language=candidate.ecosystem,
                module_path=candidate.module_path,
                version=candidate.version,
                required_operations=dedup_req,
            )
        )
        test_mode = resp.mode
        tests_run = resp.tests_run
        tests_passed = resp.tests_passed
        if tests_run > 0:
            test_pass_rate = round((tests_passed / tests_run) * 100.0, 2)
            if test_mode == "sandbox":
                passed = resp.passed and resp.exit_code == 0 and tests_passed == tests_run
                verification = "passed" if passed and not resp.failed_cases else "failed"
        notes.extend(resp.notes)
        if verification == "failed":
            failed_cases = resp.failed_cases
            notes.extend(f"Failed compatibility case: {case}" for case in failed_cases)

    return CompatibilityResult(
        source_package=candidate.source_package,
        candidate_package=candidate.name,
        target_language=candidate.ecosystem,
        covered_operations=covered,
        missing_operations=missing,
        coverage_pct=coverage_pct,
        verification=verification,
        failed_cases=failed_cases,
        test_mode=test_mode,  # type: ignore[arg-type]
        compatibility_tests_run=tests_run,
        compatibility_tests_passed=tests_passed,
        test_pass_rate_pct=test_pass_rate,
        notes=notes,
    )
