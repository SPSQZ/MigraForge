"""MigraForge Member 3 handoff contracts.

These schemas implement the M3 interfaces specified in ``TEAM_HANDOFF.md``:
the compatibility runner used by M2, progress events consumed by M4, and the
stored run result read by M2 by run ID.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SuiteCase(BaseModel):
    """One expected input/output pair of a compatibility suite."""

    case_id: str
    inputs: dict[str, Any]
    expected: float | dict[str, str]


class SuiteDefinition(BaseModel):
    """A read-only suite stored outside any agent-editable workspace."""

    suite_id: str
    workload_id: str
    source: Literal["synthetic", "live"] = "synthetic"
    expected_tests: int
    tolerance: float = 1e-6
    error_mapping: dict[str, str] = Field(default_factory=dict)
    cases: list[SuiteCase]


class RunnerRequest(BaseModel):
    """M2 calls M3's compatibility runner with a target, package, and suite."""

    target: Literal["python", "rust", "go"]
    package: str
    suite_id: str = "dot-v1"
    timeout_s: int = Field(default=10, ge=1, le=120)
    guard_lengths: bool = False


class RunnerResponse(BaseModel):
    """Compatibility result returned to M2."""

    suite_id: str
    status: Literal["passed", "failed", "error"]
    passed: int
    total: int
    failed_cases: list[str] = Field(default_factory=list)


class ProgressEvent(BaseModel):
    """One live SSE event; carries every field required by TEAM_HANDOFF.md."""

    run_id: str
    target: str
    stage: str
    attempt: int
    status: Literal["running", "passed", "failed", "skipped"]
    message: str


class TargetResult(BaseModel):
    """Measured result for one target in the M3 stored run result."""

    target: str
    build_ok: bool
    passed: int
    total: int
    runtime_ms: list[float] = Field(default_factory=list)
    peak_ram_mb: float | None = None
    cpu_pct: float | None = None


class StoredRunResult(BaseModel):
    """Stored M3 result read by M2 by run ID (schema_version 1)."""

    schema_version: int = 1
    source: Literal["synthetic", "live"]
    run_id: str
    scope_id: str
    workload_id: str
    expected_tests: int
    results: list[TargetResult]


class MappingStatus(BaseModel):
    """Fetched M2 mapping status; unverified when M2 is unavailable."""

    mapping_id: str
    target: str
    package: str | None = None
    compatibility: str = "unverified"
    error: str | None = None


class ExperimentRequest(BaseModel):
    """M4 submits scope_id + mapping_ids to M3."""

    scope_id: str
    mapping_ids: list[str] = Field(default_factory=list)
    run_id: str | None = None
    source: Literal["synthetic", "live"] = "live"
    repair_budget: int = Field(default=2, ge=0, le=5)
    timeout_s: int = Field(default=30, ge=1, le=300)
    warmup: int = Field(default=1, ge=0, le=10)
    repetitions: int = Field(default=3, ge=1, le=20)


class ExperimentAccepted(BaseModel):
    """Immediate response to POST /experiments."""

    run_id: str
    status: Literal["pending"] = "pending"
    source: Literal["synthetic", "live"] = "live"
