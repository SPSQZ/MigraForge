"""MigraForge Member 3 handoff contracts.

These schemas implement the M3 interfaces specified in ``TEAM_HANDOFF.md``:
the compatibility runner used by M2, progress events consumed by M4, and the
stored run result read by M2 by run ID.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

_SAFE_ID = r"^[A-Za-z0-9_-]+$"
_SAFE_FN = r"^[A-Za-z_][A-Za-z0-9_]*$"


class SuiteCase(BaseModel):
    """One expected input/output pair of a compatibility suite."""

    case_id: str = Field(pattern=_SAFE_ID)
    inputs: dict[str, Any]
    expected: float | dict[str, str]


class SuiteDefinition(BaseModel):
    """A read-only, scope-specific suite stored outside any agent-editable workspace.

    Suites describe one selected function/slice, never a whole repository. ``fn``
    is the function the candidate driver exposes and ``arg_order`` lists which
    ``case.inputs`` keys to pass positionally (defaults to insertion order).
    """

    suite_id: str = Field(pattern=_SAFE_ID)
    workload_id: str
    scope_id: str | None = None
    fn: str = Field(default="score", pattern=_SAFE_FN)
    arg_order: list[str] | None = None
    source: Literal["synthetic", "live"] = "synthetic"
    expected_tests: int
    tolerance: float = 1e-6
    error_mapping: dict[str, str] = Field(default_factory=dict)
    cases: list[SuiteCase] = Field(..., min_length=1, max_length=64)

    @field_validator("arg_order")
    @classmethod
    def _validate_arg_order(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and (not value or any(not k.isidentifier() for k in value)):
            raise ValueError("arg_order must be a non-empty list of valid identifiers")
        return value


class RunnerRequest(BaseModel):
    """M2 calls M3's compatibility runner with a target, package, and suite.

    Supply ``suite`` inline for an arbitrary selected scope, or ``suite_id`` to
    use a built-in/registered suite (defaults to the ``dot-v1`` fixture).
    """

    target: Literal["python", "rust", "go"]
    package: str
    suite_id: str = "dot-v1"
    suite: SuiteDefinition | None = None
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
