"""Shared Pydantic v2 contracts for the Migration Experiment platform.

Member 3 owns ExperimentConfig, ExperimentResult, ValidationResult and
co-owns BenchmarkMetrics with Member 2. Member 1 supplies ScopeItem and
InterfaceContract; Member 2 supplies TargetSpec/dependency_mapping. All models
are JSON-serializable and are the single source of truth across members.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ScopeKind(str, Enum):
    FUNCTION = "function"
    FILE = "file"
    FOLDER = "folder"
    MODULE = "module"


class TargetLanguage(str, Enum):
    PYTHON = "python"
    RUST = "rust"
    GO = "go"


class BuildSystem(str, Enum):
    CARGO = "cargo"
    GO_MODULES = "go modules"
    NONE = "none"


class InteropStrategy(str, Enum):
    BINDING = "binding"
    SUBPROCESS = "subprocess"
    REST = "rest"
    GRPC = "grpc"
    AUTO = "auto"


class ExperimentStatus(str, Enum):
    QUEUED = "queued"
    PREPARING = "preparing"
    GENERATING = "generating"
    BUILDING = "building"
    REPAIRING = "repairing"
    VALIDATING = "validating"
    BENCHMARKING = "benchmarking"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class FinalValidationStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    PARTIAL = "partial"


class FileRole(str, Enum):
    MIGRATED = "migrated"
    INTEROP = "interop"
    TEST = "test"
    CONFIG = "config"


class LogLevel(str, Enum):
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class ArtifactKind(str, Enum):
    FILE = "file"
    PATCH = "patch"
    LOG = "log"
    REPORT = "report"
    BENCHMARK = "benchmark"


class ScopeItem(BaseModel):
    """One selectable component from Member 1's repository analysis."""

    model_config = ConfigDict(populate_by_name=True)

    path: str = Field(..., description="Path relative to repository root")
    kind: ScopeKind
    symbol_name: str | None = Field(default=None, description="Function/class name when kind=function")
    line_start: int | None = None
    line_end: int | None = None


class DataField(BaseModel):
    name: str
    data_type: str
    description: str | None = None


class InterfaceContract(BaseModel):
    """Signature + I/O contract emitted by Member 1 for a scope item."""

    name: str
    signature: str
    inputs: list[DataField] = Field(default_factory=list)
    outputs: list[DataField] = Field(default_factory=list)
    data_types: dict[str, str] = Field(default_factory=dict)
    source_path: str | None = None

    @field_validator("inputs", "outputs", mode="before")
    @classmethod
    def _coerce_fields(cls, v: Any) -> Any:
        if not isinstance(v, list):
            return v
        return [
            DataField(name=item, data_type="any") if isinstance(item, str) else item
            for item in v
        ]


class TargetSpec(BaseModel):
    """One migration target + its preferred build/interop strategy."""

    language: Literal["rust", "go"]
    build_system: BuildSystem | None = None
    interop_strategy: InteropStrategy = InteropStrategy.AUTO

    @model_validator(mode="after")
    def _default_build_system(self) -> "TargetSpec":
        if self.build_system is None:
            if self.language == "rust":
                self.build_system = BuildSystem.CARGO
            elif self.language == "go":
                self.build_system = BuildSystem.GO_MODULES
        return self


class TestCaseSpec(BaseModel):
    """An existing or AI-generated input/output test case."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict, validation_alias="inputs")
    expected_output: Any = None
    source: Literal["existing", "generated"] = "generated"
    tolerance: float | None = None
    entrypoint: str | None = None

    __test__ = False

    @field_validator("inputs", mode="before")
    @classmethod
    def _coerce_inputs(cls, v: Any) -> Any:
        if v is None:
            return {}
        return v


class ExperimentConstraints(BaseModel):
    build_timeout_s: float = Field(default=300.0, gt=0)
    test_timeout_s: float = Field(default=60.0, gt=0)
    benchmark_timeout_s: float = Field(default=120.0, gt=0)
    memory_mb: int = Field(default=1024, gt=0)
    cpus: float = Field(default=2.0, gt=0)
    pids_limit: int = Field(default=256, gt=0)
    repair_budget: int = Field(default=3, ge=0)
    float_tolerance: float = Field(default=1e-6, ge=0)
    network_install_phase: bool = True
    benchmark_iterations: int = Field(default=10, ge=1)
    benchmark_warmup_iterations: int = Field(default=2, ge=0)


class LLMConfig(BaseModel):
    """Runtime LLM configuration. Never contains secrets."""

    provider: str | None = None
    model: str | None = None
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4096, gt=0)
    base_url: str | None = None


class ExperimentConfig(BaseModel):
    """Complete input contract consumed by the Migration Experiment Engine."""

    experiment_id: str = Field(..., min_length=1)
    repository_ref: str
    source_language: str = "python"
    scope: list[ScopeItem] = Field(default_factory=list)
    interface_contracts: list[InterfaceContract] = Field(default_factory=list)
    targets: list[TargetSpec] = Field(default_factory=list)
    dependency_mapping: dict[str, dict[str, str]] = Field(default_factory=dict)
    tests: list[TestCaseSpec] = Field(default_factory=list)
    constraints: ExperimentConstraints = Field(default_factory=ExperimentConstraints)
    llm_config: LLMConfig = Field(default_factory=LLMConfig)


class GeneratedFile(BaseModel):
    path: str
    language: str
    content: str
    role: FileRole = FileRole.MIGRATED


class BuildResult(BaseModel):
    success: bool = False
    log: str = ""
    duration_s: float = 0.0
    return_code: int | None = None
    command: str | None = None


class FailedTest(BaseModel):
    test_id: str
    name: str | None = None
    expected: Any = None
    actual: Any = None
    error: str | None = None


class EquivalenceCheck(BaseModel):
    test_id: str
    expected: Any = None
    actual: Any = None
    match: bool = False
    tolerance: float | None = None
    error: str | None = None


class ValidationResult(BaseModel):
    target: str
    build_success: bool = False
    build_log: str = ""
    tests_total: int = 0
    tests_passed: int = 0
    tests_failed: int = 0
    failed_tests: list[FailedTest] = Field(default_factory=list)
    output_equivalence: list[EquivalenceCheck] = Field(default_factory=list)
    repair_attempts: int = 0
    final_status: FinalValidationStatus = FinalValidationStatus.FAILED
    errors: list[str] = Field(default_factory=list)


class BenchmarkMetrics(BaseModel):
    """Co-owned with Member 2. Synthetic=True marks mock-mode fixture values."""

    target: str
    execution_time_ms: float = 0.0
    cpu_time_ms: float = 0.0
    peak_memory_mb: float = 0.0
    startup_time_ms: float = 0.0
    iterations: int = 0
    warmup_iterations: int = 0
    measured_at: str = ""
    notes: str | None = None
    synthetic: bool = False


class LogEntry(BaseModel):
    phase: str
    level: LogLevel = LogLevel.INFO
    message: str
    timestamp: str


class ArtifactRef(BaseModel):
    name: str
    kind: ArtifactKind = ArtifactKind.FILE
    path: str
    size_bytes: int = 0
    media_type: str = "application/octet-stream"


class ExperimentResult(BaseModel):
    experiment_id: str
    target: str
    status: ExperimentStatus = ExperimentStatus.QUEUED
    progress: float = 0.0
    generated_files: list[GeneratedFile] = Field(default_factory=list)
    build: BuildResult = Field(default_factory=BuildResult)
    validation: ValidationResult | None = None
    benchmarks: BenchmarkMetrics | None = None
    logs: list[LogEntry] = Field(default_factory=list)
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    git_patch: str | None = None
    errors: list[str] = Field(default_factory=list)
    started_at: str | None = None
    finished_at: str | None = None


class SSEEvent(BaseModel):
    """Live event streamed by GET /experiments/{id}/stream."""

    experiment_id: str
    target: str
    phase: str
    status: ExperimentStatus
    progress: float = 0.0
    message: str = ""
    timestamp: str


class ExperimentCreateResponse(BaseModel):
    experiment_id: str
    status: ExperimentStatus = ExperimentStatus.QUEUED
    targets: list[str] = Field(default_factory=list)


class ExperimentStatusResponse(BaseModel):
    experiment_id: str
    overall_status: ExperimentStatus = ExperimentStatus.QUEUED
    targets: dict[str, ExperimentStatus] = Field(default_factory=dict)
    progress: float = 0.0
