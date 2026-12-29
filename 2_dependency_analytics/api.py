"""FastAPI router and standalone app for Member 2 (Dependency Intelligence & Analytics).

Usage:
  Standalone:  uvicorn api:app --reload --port 8002
  Integrated:  from api import router as dependency_analytics_router
               app.include_router(dependency_analytics_router)
"""

from __future__ import annotations

import os

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from analytics import analyze_baseline, analyze_roi, compare_targets
from dependency_engine import (
    HttpSandboxRunner,
    MockSandboxRunner,
    SandboxRunner,
    analyze_scope_usage,
    discover_candidates,
    generate_config,
    rank_candidates,
)
from handoff import (
    AnalysisRequest,
    MappingRecord,
    RunAdvice,
    RunComparison,
    ScopeAnalysis,
    analyze_by_id,
    fetch_run,
    lookup_mapping,
)
from intelligence import build_intelligence_report, determine_verification_mode, recommend_targets
from pydantic import BaseModel, Field
from schemas import (
    BaselineAnalysisRequest,
    BaselineReport,
    ComparisonReport,
    ComparisonRequest,
    CostAssumptions,
    DependencyConfigArtifact,
    DependencyConfigRequest,
    DependencyMapping,
    DependencyRankRequest,
    DependencySearchRequest,
    MigrationROIReport,
    PriorityPreset,
    ROIAnalysisRequest,
    ROIPriorities,
    UsageAnalysisReport,
)

router = APIRouter(tags=["Dependency Intelligence & Analytics"])


def _get_sandbox_runner() -> SandboxRunner:
    sandbox_url = os.getenv("M3_SANDBOX_URL") or os.getenv("M3_BASE_URL")
    if sandbox_url:
        return HttpSandboxRunner(base_url=sandbox_url)
    return MockSandboxRunner()


@router.get("/health")
def health() -> dict[str, str]:
    sandbox_url = os.getenv("M3_SANDBOX_URL") or os.getenv("M3_BASE_URL")
    return {
        "status": "ok",
        "module": "2_dependency_analytics",
        "sandbox_mode": "http" if sandbox_url else "mock",
        "github_token_configured": "yes" if os.getenv("GITHUB_TOKEN") else "no",
    }


@router.post("/dependencies/analyze")
def analyze_dependencies(scope: AnalysisRequest) -> ScopeAnalysis | UsageAnalysisReport:
    """Extract external/stdlib Python libraries and observed operations from selected code."""
    if scope.scope_id is not None:
        return analyze_by_id(scope)
    if not scope.files and not scope.extracted_dependencies:
        raise HTTPException(400, "Provide files, source_code, extracted_dependencies or scope_id.")
    return analyze_scope_usage(scope)


@router.get("/dependencies/{mapping_id}")
def get_mapping(mapping_id: str) -> MappingRecord:
    """Return the selected package, compatibility evidence and manifest for Member 3."""
    return lookup_mapping(mapping_id)


@router.post("/dependencies/search", response_model=list[DependencyMapping])
def search_dependencies(req: DependencySearchRequest) -> list[DependencyMapping]:
    """Discover and baseline-rank replacement candidates across target languages."""
    mappings: list[DependencyMapping] = []
    for pkg in req.packages:
        for target in req.target_languages:
            if target == "python":
                continue
            cands = discover_candidates(
                pkg,
                target,
                use_live_apis=req.use_live_apis,
                max_candidates=req.max_candidates_per_target,
            )
            mappings.append(rank_candidates(pkg, target, cands))
    return mappings


@router.post("/dependencies/rank", response_model=DependencyMapping)
def rank_dependency_candidates(req: DependencyRankRequest) -> DependencyMapping:
    """Rank candidates for one package against required operations (optionally testing in sandbox)."""
    if req.target_language == "python":
        raise HTTPException(status_code=400, detail="target_language must be a non-baseline target.")
    cands = discover_candidates(
        req.source_package,
        req.target_language,
        use_live_apis=req.use_live_apis,
        max_candidates=req.max_candidates,
    )
    runner = _get_sandbox_runner() if req.run_compatibility_tests else None
    return rank_candidates(
        req.source_package,
        req.target_language,
        cands,
        required_operations=req.required_operations,
        sandbox_runner=runner,
    )


@router.post("/dependencies/config", response_model=DependencyConfigArtifact)
def build_dependency_config(req: DependencyConfigRequest) -> DependencyConfigArtifact:
    """Generate a starter Cargo.toml or go.mod from ranked DependencyMappings."""
    try:
        return generate_config(
            req.mappings,
            target_language=req.target_language,
            package_name=req.package_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/analytics/baseline", response_model=BaselineReport)
def compute_baseline(req: BaselineAnalysisRequest) -> BaselineReport:
    """Compute baseline Python complexity metrics and dependency summary."""
    return analyze_baseline(req.scope, baseline_benchmark=req.baseline_benchmark)


@router.post("/analytics/compare")
def compute_comparison(req: ComparisonRequest) -> RunComparison | ComparisonReport:
    """Normalize raw benchmark results and produce a multi-target comparison report."""
    if (req.run_id is None) == (req.benchmarks is None):
        raise HTTPException(400, "Provide exactly one of run_id or benchmarks.")
    if req.run_id:
        run, report = fetch_run(req.run_id)
        if report.blocked:
            raise HTTPException(409, "Comparison blocked. Python baseline failed validation.")
        valid = [
            r
            for r in report.targets
            if r.eligible_for_recommendation and r.target_language != report.baseline_language
        ]
        return RunComparison(
            run_id=run.run_id,
            source=run.source,
            baseline=report.baseline_language,
            eligible=[r.target_language for r in valid],
            speedup={r.target_language: r.speedup_vs_baseline for r in valid if r.speedup_vs_baseline},
            excluded={
                r.target_language: " ".join(r.disqualification_reasons)
                for r in report.targets
                if not r.eligible_for_recommendation
            },
            report=report,
        )
    assert req.benchmarks
    try:
        report = compare_targets(
            req.benchmarks,
            project_name=req.project_name,
            baseline_language=req.baseline_language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if report.blocked:
        raise HTTPException(409, "Comparison blocked. Baseline failed validation.")
    return report


@router.post("/analytics/roi")
def compute_roi(req: ROIAnalysisRequest) -> RunAdvice | MigrationROIReport:
    """Compute weighted ROI scores and a final migration recommendation."""
    if sum(value is not None for value in (req.run_id, req.comparison, req.benchmarks)) != 1:
        raise HTTPException(400, "Provide exactly one of run_id, comparison or benchmarks.")
    run = None
    if req.run_id:
        run, comparison = fetch_run(req.run_id)
    elif req.comparison is not None:
        comparison = req.comparison
    else:
        try:
            comparison = compare_targets(
                req.benchmarks or [],
                project_name=req.project_name,
                baseline_language=req.baseline_language,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if comparison.blocked:
        raise HTTPException(409, "Recommendation blocked. Baseline failed validation.")

    if req.priorities is not None:
        priorities = req.priorities
    elif req.priority_preset is not None:
        priorities = ROIPriorities.from_preset(req.priority_preset)
    else:
        priorities = ROIPriorities()

    try:
        report = analyze_roi(
            comparison,
            priorities=priorities,
            cost_assumptions=req.cost_assumptions,
            affected_components_count=req.affected_components_count,
            blast_radius_risk=req.blast_radius_risk,
            retain_threshold_margin=req.retain_threshold_margin,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if run is None:
        return report
    winner = report.recommendation.recommended_target
    financial = next(row.financial_estimate for row in report.targets if row.target_language == winner)
    return RunAdvice(
        run_id=run.run_id,
        source=run.source,
        recommendation=winner,
        reason=report.recommendation.explanation,
        payback_months=financial.estimated_payback_months if financial else None,
        report=report,
    )


class IntelligenceTargetsRequest(BaseModel):
    primary_language: str = "Unknown"
    frameworks: list[str] = Field(default_factory=list)
    role: str = "library_or_cli"
    platform_flags: list[str] = Field(default_factory=list)
    selected_paths: list[str] = Field(default_factory=list)


class IntelligenceAnalyzeRequest(BaseModel):
    analysis: dict
    selected_paths: list[str] = Field(default_factory=list)
    target: str
    priority_preset: PriorityPreset = "balanced"
    cost_assumptions: CostAssumptions | None = None


@router.post("/intelligence/targets")
def get_smart_targets(req: IntelligenceTargetsRequest) -> dict:
    """Return same-family ranked target recommendations and verification strategy."""
    recs = recommend_targets(req.primary_language, req.frameworks, req.role, req.platform_flags)
    top_target = recs[0]["id"] if recs else "Rust"
    v_mode, v_note = determine_verification_mode(
        req.primary_language, req.selected_paths, top_target, req.platform_flags
    )
    return {
        "primary_language": req.primary_language,
        "frameworks": req.frameworks,
        "role": req.role,
        "recommendations": recs,
        "verification_mode": v_mode,
        "verification_note": v_note,
    }


@router.post("/intelligence/analyze")
def analyze_migration_intelligence(req: IntelligenceAnalyzeRequest) -> dict:
    """Generate full Migration Intelligence report (compatibility, phased plan, tests, ROI)."""
    if not req.target.strip():
        raise HTTPException(status_code=400, detail="Choose or enter a target language/framework.")
    return build_intelligence_report(
        req.analysis,
        req.selected_paths,
        req.target.strip(),
        priority_preset=req.priority_preset,
        cost_assumptions=req.cost_assumptions,
    )


app = FastAPI(
    title="MigraForge — Dependency Intelligence & Analytics API",
    version="0.2.0",
    description="Member 2 backend module: dependency replacement, multi-language migration intelligence, comparison, and ROI.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)

