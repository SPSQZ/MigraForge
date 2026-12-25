"""Shared Pydantic v2 schemas for Member 2 (Dependency Intelligence & Analytics).

These models align with the shared contracts defined in the Migration Experiment
team brief:
  - DependencyCandidate, DependencyMapping
  - BenchmarkMetrics (shared with Member 3)
  - ComparisonReport, MigrationROIReport
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

TargetLanguage = Literal["python", "rust", "go", "cpp"]
NonBaselineTarget = Literal["rust", "go", "cpp"]
RiskLevel = Literal["low", "medium", "high"]
EffortLevel = Literal["low", "medium", "high"]
ValidationStatus = Literal["valid", "failed_tests", "build_failed", "skipped"]
DataOrigin = Literal["measured", "synthetic_fixture", "estimated", "replayed"]
PriorityPreset = Literal["balanced", "performance_first", "low_risk", "cost_saving"]
ResourceID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}$")]
Verification = Literal["unverified", "passed", "failed"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Input models (compatible with Member 1's handoff)
# ---------------------------------------------------------------------------


class SourceFileInput(BaseModel):
    """A single source file passed directly or loaded from disk."""

    model_config = ConfigDict(extra="ignore")

    path: str = Field(..., description="Relative or display path of the file.")
    content: str = Field(..., description="Python source code content.")


class ScopeInput(BaseModel):
    """Lightweight Member 1 -> Member 2 input contract."""

    model_config = ConfigDict(extra="ignore")

    project_name: str = "unnamed_project"
    source_language: Literal["python"] = "python"
    target_languages: list[TargetLanguage] = Field(
        default_factory=lambda: ["rust", "go"],
        validation_alias=AliasChoices("target_languages", "targets"),
    )
    files: list[SourceFileInput] = Field(default_factory=list)
    extracted_dependencies: list[str] = Field(default_factory=list)
    affected_components: list[str] = Field(default_factory=list)
    blast_radius_risk: RiskLevel = "low"

    @model_validator(mode="before")
    @classmethod
    def from_scope_snippet(cls, data: Any) -> Any:
        if isinstance(data, dict) and "source_code" in data:
            data = dict(data)
            data.setdefault(
                "files", [{"path": data.get("path", "scope.py"), "content": data["source_code"]}]
            )
            data.setdefault("extracted_dependencies", data.get("imports", []))
            data.setdefault("affected_components", data.get("affected_callers", []))
        return data


# ---------------------------------------------------------------------------
# Dependency Replacement Engine schemas
# ---------------------------------------------------------------------------


class LibraryUsage(BaseModel):
    """Extracted usage of a single external or stdlib Python library."""

    package: str = Field(..., description="Normalized package name (e.g., pandas, pillow).")
    import_names: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    operations: list[str] = Field(
        default_factory=list,
        description="Observed functions/methods/attributes used (e.g., read_csv, groupby).",
    )
    is_stdlib: bool = False
    files: list[str] = Field(default_factory=list)
    call_sites: int = 0


class UsageAnalysisReport(BaseModel):
    """Output of static AST usage extraction."""

    files_analyzed: int
    external_dependencies: list[LibraryUsage] = Field(default_factory=list)
    stdlib_dependencies: list[LibraryUsage] = Field(default_factory=list)
    parse_errors: list[dict[str, str]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ScoreBreakdown(BaseModel):
    """Transparent component scores (each 0-100) contributing to total candidate rank."""

    functionality: float = Field(..., ge=0.0, le=100.0)
    maintenance: float = Field(..., ge=0.0, le=100.0)
    community: float = Field(..., ge=0.0, le=100.0)
    license: float = Field(..., ge=0.0, le=100.0)
    integration_ease: float = Field(..., ge=0.0, le=100.0)
    compatibility_tests: float | None = Field(default=None, ge=0.0, le=100.0)


class CompatibilityResult(BaseModel):
    """Static + optional sandbox compatibility evaluation for a candidate library."""

    source_package: str
    candidate_package: str
    target_language: TargetLanguage
    covered_operations: list[str] = Field(default_factory=list)
    missing_operations: list[str] = Field(default_factory=list)
    coverage_pct: float = Field(..., ge=0.0, le=100.0)
    test_mode: Literal["mock", "sandbox", "static_only"] = "static_only"
    verification: Verification = "unverified"
    failed_cases: list[str] = Field(default_factory=list)
    compatibility_tests_run: int = 0
    compatibility_tests_passed: int = 0
    test_pass_rate_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    notes: list[str] = Field(default_factory=list)


class DependencyCandidate(BaseModel):
    """A potential replacement library in a target language (not a guaranteed equivalent)."""

    name: str
    ecosystem: TargetLanguage
    source_package: str
    version: str | None = None
    module_path: str | None = Field(
        default=None,
        description="Import/module path (especially for Go, e.g. github.com/go-gota/gota).",
    )
    description: str = ""
    license: str | None = None
    repository_url: str | None = None
    homepage_url: str | None = None
    downloads: int | None = None
    stars: int | None = None
    open_issues: int | None = None
    last_updated: str | None = None
    archived: bool = False
    is_stdlib: bool = False
    source: Literal["seed", "crates_io", "go_proxy", "github", "hybrid"] = "seed"
    integration_effort: EffortLevel = "medium"
    interoperability_note: str | None = None
    supported_operations: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    compatibility: CompatibilityResult | None = None
    score: float | None = Field(default=None, ge=0.0, le=100.0)
    score_breakdown: ScoreBreakdown | None = None
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)


class DependencyMapping(BaseModel):
    """Ranked replacement mapping from one source package to candidates in one target language."""

    source_package: str
    target_language: TargetLanguage
    required_operations: list[str] = Field(default_factory=list)
    candidates: list[DependencyCandidate] = Field(default_factory=list)
    recommended_candidate: str | None = None
    recommended_coverage_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    disclaimer: str = "Candidates are evaluated alternatives, not guaranteed drop-in equivalents."


class DependencyConfigArtifact(BaseModel):
    """Generated target dependency manifest snippet (e.g., Cargo.toml or go.mod)."""

    target_language: TargetLanguage
    filename: str
    content: str
    included_packages: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CompatibilityTestRequest(BaseModel):
    """Contract sent to Member 3's reusable sandbox runner."""

    source_package: str
    candidate_package: str
    target_language: TargetLanguage
    module_path: str | None = None
    version: str | None = None
    required_operations: list[str] = Field(default_factory=list)
    timeout_seconds: int = Field(default=30, ge=1, le=300)


class CompatibilityTestResponse(BaseModel):
    """Contract returned by Member 3's reusable sandbox runner."""

    passed: bool
    tests_run: int = Field(default=0, ge=0)
    tests_passed: int = Field(default=0, ge=0)
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    duration_ms: float | None = None
    mode: Literal["mock", "sandbox"] = "mock"
    failed_cases: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_counts(self) -> CompatibilityTestResponse:
        if self.tests_passed > self.tests_run:
            raise ValueError("Passed tests cannot exceed executed tests.")
        return self


# ---------------------------------------------------------------------------
# Analytics, Comparison & ROI schemas (BenchmarkMetrics shared with Member 3)
# ---------------------------------------------------------------------------


class CodeComplexityMetrics(BaseModel):
    """Static code complexity and size indicators."""

    lines_of_code: int = Field(..., ge=0)
    non_empty_lines: int = Field(..., ge=0)
    comment_lines: int = Field(..., ge=0)
    function_count: int = Field(..., ge=0)
    class_count: int = Field(..., ge=0)
    avg_cyclomatic_complexity: float = Field(..., ge=0.0)
    max_cyclomatic_complexity: int = Field(..., ge=0)
    external_dependency_count: int = Field(..., ge=0)
    maintainability_indicator: Literal["high", "medium", "low"] = "medium"


class BaselineReport(BaseModel):
    """Baseline metrics for the original Python codebase."""

    project_name: str
    source_language: TargetLanguage = "python"
    complexity: CodeComplexityMetrics
    dependencies: list[str] = Field(default_factory=list)
    baseline_benchmark: BenchmarkMetrics | None = None
    notes: list[str] = Field(default_factory=list)


class BenchmarkMetrics(BaseModel):
    """Shared M2 <-> M3 benchmark contract for a single target run."""

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    target_language: TargetLanguage
    execution_time_ms: float | None = Field(default=None, ge=0.0)
    latency_p95_ms: float | None = Field(default=None, ge=0.0)
    throughput_ops_per_sec: float | None = Field(default=None, ge=0.0)
    peak_ram_mb: float | None = Field(default=None, ge=0.0)
    avg_cpu_pct: float | None = Field(default=None, ge=0.0)
    gpu_utilization_pct: float | None = Field(default=None, ge=0.0)
    build_success: bool = True
    timed_out: bool = False
    workload_id: str | None = None
    expected_tests: int | None = Field(default=None, ge=1)
    compatibility: Verification | None = None
    tests_total: int = Field(default=0, ge=0)
    tests_passed: int = Field(default=0, ge=0)
    dependency_coverage_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    dependency_count: int | None = Field(default=None, ge=0)
    lines_of_code: int | None = Field(default=None, ge=0)
    cyclomatic_complexity: float | None = Field(default=None, ge=0.0)
    repair_attempts: int = Field(default=0, ge=0)
    migration_effort: EffortLevel | None = None
    integration_risk: RiskLevel | None = None
    data_origin: DataOrigin = "measured"
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_counts(self) -> BenchmarkMetrics:
        if self.tests_passed > self.tests_total:
            raise ValueError("Passed tests cannot exceed total tests.")
        return self

    @property
    def test_pass_rate_pct(self) -> float | None:
        if self.tests_total <= 0:
            return None
        return round((self.tests_passed / self.tests_total) * 100.0, 2)


class TargetComparisonEntry(BaseModel):
    """Normalized comparison row for a single target technology."""

    model_config = ConfigDict(allow_inf_nan=False)

    target_language: TargetLanguage
    status: ValidationStatus
    eligible_for_recommendation: bool
    disqualification_reasons: list[str] = Field(default_factory=list)
    execution_time_ms: float | None = None
    speedup_vs_baseline: float | None = None
    peak_ram_mb: float | None = None
    ram_reduction_pct: float | None = None
    avg_cpu_pct: float | None = None
    throughput_ops_per_sec: float | None = None
    functional_test_pass_rate_pct: float | None = None
    dependency_coverage_pct: float | None = None
    migration_effort: EffortLevel = "medium"
    integration_risk: RiskLevel = "medium"
    repair_attempts: int = 0
    lines_of_code: int | None = None
    dependency_count: int | None = None
    data_origin: DataOrigin = "measured"


class ComparisonReport(BaseModel):
    """Multi-target normalized comparison produced from raw benchmark metrics."""

    project_name: str
    blocked: bool = False
    baseline_language: TargetLanguage = "python"
    generated_at: datetime = Field(default_factory=_utc_now)
    targets: list[TargetComparisonEntry] = Field(default_factory=list)
    fastest_valid_target: TargetLanguage | None = None
    lowest_ram_valid_target: TargetLanguage | None = None
    lowest_effort_valid_target: TargetLanguage | None = None
    fastest_overall_target: TargetLanguage | None = None
    warnings: list[str] = Field(default_factory=list)
    data_origin: DataOrigin = "measured"


class ROIPriorities(BaseModel):
    """Weights controlling how ROI scores combine evaluation categories."""

    model_config = ConfigDict(allow_inf_nan=False)

    performance: float = Field(default=0.25, ge=0.0)
    resources: float = Field(default=0.15, ge=0.0)
    code_quality: float = Field(default=0.10, ge=0.0)
    dependencies: float = Field(default=0.15, ge=0.0)
    effort: float = Field(default=0.15, ge=0.0)
    risk: float = Field(default=0.15, ge=0.0)
    financial: float = Field(default=0.05, ge=0.0)

    def normalized(self) -> dict[str, float]:
        raw = self.model_dump()
        total = sum(raw.values())
        if total <= 0:
            equal = 1.0 / len(raw)
            return {k: equal for k in raw}
        return {k: v / total for k, v in raw.items()}

    @classmethod
    def from_preset(cls, preset: PriorityPreset) -> ROIPriorities:
        presets: dict[PriorityPreset, dict[str, float]] = {
            "balanced": {
                "performance": 0.25,
                "resources": 0.15,
                "code_quality": 0.10,
                "dependencies": 0.15,
                "effort": 0.15,
                "risk": 0.15,
                "financial": 0.05,
            },
            "performance_first": {
                "performance": 0.45,
                "resources": 0.20,
                "code_quality": 0.05,
                "dependencies": 0.10,
                "effort": 0.05,
                "risk": 0.10,
                "financial": 0.05,
            },
            "low_risk": {
                "performance": 0.10,
                "resources": 0.05,
                "code_quality": 0.10,
                "dependencies": 0.20,
                "effort": 0.20,
                "risk": 0.30,
                "financial": 0.05,
            },
            "cost_saving": {
                "performance": 0.15,
                "resources": 0.25,
                "code_quality": 0.05,
                "dependencies": 0.10,
                "effort": 0.15,
                "risk": 0.10,
                "financial": 0.20,
            },
        }
        return cls(**presets[preset])


class CostAssumptions(BaseModel):
    """Explicit user-supplied assumptions required for financial ROI estimates."""

    model_config = ConfigDict(allow_inf_nan=False)

    monthly_infra_cost_usd: float | None = Field(default=None, ge=0.0)
    migrated_component_infra_share: float | None = Field(default=None, ge=0.0, le=1.0)
    engineering_hourly_rate_usd: float | None = Field(default=None, ge=0.0)
    estimated_migration_hours: dict[TargetLanguage, Annotated[float, Field(ge=0)]] = Field(
        default_factory=dict
    )
    annual_maintenance_cost_usd: float | None = Field(default=None, ge=0.0)
    annual_maintenance_delta_pct: float = Field(
        default=0.0,
        ge=-100.0,
        description="Expected relative maintenance cost change vs baseline (+ higher, - lower).",
    )


class FinancialEstimate(BaseModel):
    """Transparent financial estimate derived from explicit CostAssumptions."""

    estimated_migration_cost_usd: float
    estimated_monthly_infra_savings_usd: float
    estimated_monthly_net_savings_usd: float
    estimated_payback_months: float | None = None
    estimated_12m_net_usd: float
    assumptions_used: dict[str, Any] = Field(default_factory=dict)
    disclaimer: str = (
        "Financial ROI is an estimate based on user-supplied cost and effort assumptions, "
        "not measured runtime data alone."
    )


class TargetROIScore(BaseModel):
    """Category-level and overall ROI score for one target technology."""

    target_language: TargetLanguage
    status: ValidationStatus
    eligible: bool
    overall_score: float = Field(..., ge=0.0, le=100.0)
    category_scores: dict[str, float] = Field(default_factory=dict)
    financial_estimate: FinancialEstimate | None = None
    strengths: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class RecommendationSummary(BaseModel):
    """Final evidence-based migration recommendation."""

    recommended_target: TargetLanguage
    retain_original: bool
    confidence: Literal["high", "medium", "low"]
    headline: str
    rationale: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    explanation: str


class MigrationROIReport(BaseModel):
    """Full Migration ROI report ready for Member 4's dashboard."""

    project_name: str
    baseline_language: TargetLanguage = "python"
    generated_at: datetime = Field(default_factory=_utc_now)
    weights_used: dict[str, float] = Field(default_factory=dict)
    retain_threshold_margin: float = 5.0
    targets: list[TargetROIScore] = Field(default_factory=list)
    recommendation: RecommendationSummary
    data_origin: DataOrigin = "measured"
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# FastAPI request wrappers
# ---------------------------------------------------------------------------


class DependencySearchRequest(BaseModel):
    packages: list[str] = Field(..., min_length=1)
    target_languages: list[TargetLanguage] = Field(default_factory=lambda: ["rust", "go"])
    use_live_apis: bool = True
    max_candidates_per_target: int = Field(default=5, ge=1, le=20)


class DependencyRankRequest(BaseModel):
    source_package: str
    target_language: TargetLanguage
    required_operations: list[str] = Field(default_factory=list)
    use_live_apis: bool = True
    run_compatibility_tests: bool = False
    max_candidates: int = Field(default=5, ge=1, le=20)


class DependencyConfigRequest(BaseModel):
    mappings: list[DependencyMapping]
    target_language: TargetLanguage
    package_name: str = "migrated_module"


class BaselineAnalysisRequest(BaseModel):
    scope: ScopeInput
    baseline_benchmark: BenchmarkMetrics | None = None


class ComparisonRequest(BaseModel):
    project_name: str = "unnamed_project"
    baseline_language: TargetLanguage = "python"
    benchmarks: list[BenchmarkMetrics] | None = Field(default=None, min_length=1)
    run_id: ResourceID | None = None


class ROIAnalysisRequest(BaseModel):
    run_id: ResourceID | None = None
    comparison: ComparisonReport | None = None
    benchmarks: list[BenchmarkMetrics] | None = None
    project_name: str = "unnamed_project"
    baseline_language: TargetLanguage = "python"
    priority_preset: PriorityPreset | None = Field(
        default=None, validation_alias=AliasChoices("priority_preset", "priority")
    )
    priorities: ROIPriorities | None = None
    cost_assumptions: CostAssumptions | None = None
    affected_components_count: int = Field(default=0, ge=0)
    blast_radius_risk: RiskLevel = "low"
    retain_threshold_margin: float = Field(default=5.0, ge=0.0, le=50.0)
