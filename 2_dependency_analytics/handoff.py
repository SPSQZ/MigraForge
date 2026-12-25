"""Adapters for the ID-based M1/M3/M4 flow in TEAM_HANDOFF.md."""

from __future__ import annotations

import os
from collections import OrderedDict
from statistics import median
from threading import Lock
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, FiniteFloat, ValidationError

from analytics import compare_targets
from dependency_engine import (
    HttpSandboxRunner,
    analyze_scope_usage,
    discover_candidates,
    generate_cargo_toml,
    generate_go_mod,
    rank_candidates,
)
from schemas import (
    BenchmarkMetrics,
    ComparisonReport,
    DependencyConfigArtifact,
    MigrationROIReport,
    ResourceID,
    ScopeInput,
    TargetLanguage,
    UsageAnalysisReport,
    Verification,
)


def _fetch(service: str, path: str) -> dict:
    base = os.getenv(f"{service}_BASE_URL")
    if not base:
        raise HTTPException(503, f"Set {service}_BASE_URL to use this endpoint by ID.")
    try:
        response = httpx.get(f"{base.rstrip('/')}/{path}", timeout=10)
        if response.status_code == 404:
            raise HTTPException(404, f"{service} could not find the requested ID.")
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict):
            return data
    except (httpx.HTTPError, ValueError):
        pass
    raise HTTPException(502, f"Could not read a valid response from {service}.")


class AnalysisRequest(ScopeInput):
    scope_id: ResourceID | None = None
    use_live_apis: bool = False
    run_compatibility_tests: bool = True


class MappingRecord(BaseModel):
    mapping_id: str = Field(default_factory=lambda: uuid4().hex)
    scope_id: str
    target: TargetLanguage
    operation: str | None
    operations: list[str]
    package: str | None
    version: str | None
    compatibility: Verification
    missing: list[str]
    manifest: DependencyConfigArtifact | None
    notes: list[str]


class ScopeAnalysis(UsageAnalysisReport):
    scope_id: str
    mappings: list[MappingRecord]


# Short-lived, single-worker demo. Keep only generated mappings, never the source.
_mappings: OrderedDict[str, MappingRecord] = OrderedDict()
_lock = Lock()
_MAX_MAPPINGS = 512


def lookup_mapping(mapping_id: str) -> MappingRecord:
    with _lock:
        result = _mappings.get(mapping_id)
    if result is None:
        raise HTTPException(404, "Mapping unavailable. Analyze the scope again.")
    return result


def analyze_by_id(req: AnalysisRequest) -> ScopeAnalysis:
    assert req.scope_id is not None
    if not req.target_languages or set(req.target_languages) - {"rust", "go"}:
        raise HTTPException(400, "Select at least one of rust and go.")
    scope: ScopeInput = req
    if not req.files:
        data = _fetch("M1", f"scopes/{req.scope_id}")
        if data.get("scope_id") != req.scope_id:
            raise HTTPException(502, "M1 returned a different scope.")
        try:
            scope = ScopeInput.model_validate(data)
        except ValidationError as exc:
            raise HTTPException(502, "Invalid M1 scope.") from exc
        if not scope.files:
            raise HTTPException(502, "M1 did not return any selected code.")

    usage = analyze_scope_usage(scope)
    targets = list(dict.fromkeys(req.target_languages))
    if len(usage.external_dependencies) * len(targets) > _MAX_MAPPINGS:
        raise HTTPException(413, "Select a smaller scope.")
    runner_url = os.getenv("M3_SANDBOX_URL") or os.getenv("M3_BASE_URL")
    runner = HttpSandboxRunner(runner_url) if req.run_compatibility_tests and runner_url else None
    records = []
    for dep in usage.external_dependencies:
        for target in targets:
            candidates = discover_candidates(dep.package, target, use_live_apis=req.use_live_apis)
            mapping = rank_candidates(
                dep.package, target, candidates, dep.operations, sandbox_runner=runner
            )
            # Show failed attempts for repair, without recommending or pinning a failed package.
            selected = next(
                (c for c in mapping.candidates if c.name == mapping.recommended_candidate), None
            )
            candidate = selected or next((c for c in mapping.candidates if not c.archived), None)
            check = candidate.compatibility if candidate else None
            manifest = None
            if selected:
                manifest = (
                    generate_cargo_toml([mapping], pin_exact=True)
                    if target == "rust"
                    else generate_go_mod([mapping])
                )
            operations = [f"{dep.package}.{op}" for op in dep.operations]
            records.append(
                MappingRecord(
                    scope_id=req.scope_id,
                    target=target,
                    operation=operations[0] if len(operations) == 1 else None,
                    operations=operations,
                    package=(candidate.module_path or candidate.name) if candidate else None,
                    version=candidate.version if candidate else None,
                    compatibility=check.verification if check else "unverified",
                    missing=check.missing_operations + check.failed_cases if check else dep.operations,
                    manifest=manifest,
                    notes=check.notes + candidate.cons
                    if check and candidate
                    else [f"No suitable candidate for {dep.package}."],
                )
            )
    with _lock:
        for record in records:
            _mappings[record.mapping_id] = record
        while len(_mappings) > _MAX_MAPPINGS:
            _mappings.popitem(last=False)
    return ScopeAnalysis(**usage.model_dump(), scope_id=req.scope_id, mappings=records)


class RunRow(BaseModel):
    target: TargetLanguage
    build_ok: bool
    passed: int = Field(ge=0)
    total: int = Field(ge=0)
    runtime_ms: list[FiniteFloat] = Field(default_factory=list)
    peak_ram_mb: FiniteFloat | None = Field(default=None, ge=0)
    cpu_pct: FiniteFloat | None = Field(default=None, ge=0)
    workload_id: str | None = Field(default=None, min_length=1)
    timed_out: bool = False
    status: Literal["passed", "failed", "timed_out", "skipped", "completed"] | None = None
    compatibility: Verification | None = None
    dependency_coverage_pct: float | None = None
    repair_attempts: int = 0


class StoredRun(BaseModel):
    schema_version: Literal[1]
    run_id: ResourceID
    scope_id: ResourceID
    workload_id: str = Field(min_length=1)
    expected_tests: int = Field(ge=1)
    source: Literal["synthetic", "measured", "live", "replayed", "estimated"]
    results: list[RunRow] = Field(min_length=1)

    def compare(self) -> ComparisonReport:
        origin = {"synthetic": "synthetic_fixture", "live": "measured"}.get(self.source, self.source)
        benchmarks = []
        for row in self.results:
            samples = row.runtime_ms
            valid_times = samples and min(samples) > 0 and row.status not in {"failed", "skipped"}
            benchmarks.append(
                BenchmarkMetrics(
                    target_language=row.target,
                    execution_time_ms=median(samples) if valid_times else None,
                    workload_id=row.workload_id or self.workload_id,
                    expected_tests=self.expected_tests,
                    build_success=row.build_ok,
                    tests_passed=row.passed,
                    tests_total=row.total,
                    timed_out=row.timed_out or row.status == "timed_out",
                    compatibility=row.compatibility,
                    peak_ram_mb=row.peak_ram_mb,
                    avg_cpu_pct=row.cpu_pct,
                    data_origin=origin,
                    dependency_coverage_pct=row.dependency_coverage_pct,
                    repair_attempts=row.repair_attempts,
                )
            )
        return compare_targets(benchmarks, project_name=self.scope_id)


def fetch_run(run_id: str) -> tuple[StoredRun, ComparisonReport]:
    data = _fetch("M3", f"experiments/{run_id}")
    if data.get("run_id") != run_id:
        raise HTTPException(502, "M3 returned a different experiment.")
    if data.get("status") in ("pending", "running", "failed", "cancelled", "timed_out"):
        raise HTTPException(409, "Experiment has no complete result.")
    try:
        run = StoredRun.model_validate(data)
        return run, run.compare()
    except ValueError as exc:
        raise HTTPException(
            502, "Invalid M3 experiment. Check the baseline, suite and measurements."
        ) from exc


class RunComparison(BaseModel):
    run_id: str
    source: str
    baseline: TargetLanguage
    eligible: list[TargetLanguage]
    speedup: dict[str, float]
    excluded: dict[str, str]
    report: ComparisonReport


class RunAdvice(BaseModel):
    run_id: str
    source: str
    recommendation: TargetLanguage
    reason: str
    payback_months: float | None
    report: MigrationROIReport
