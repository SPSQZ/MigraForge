"""Original codebase baseline analyzer combining complexity, usage, and benchmark data."""

from __future__ import annotations

from dependency_engine.usage_analyzer import analyze_scope_usage
from schemas import BaselineReport, BenchmarkMetrics, ScopeInput

from .complexity import analyze_python_complexity


def analyze_baseline(
    scope: ScopeInput,
    baseline_benchmark: BenchmarkMetrics | None = None,
) -> BaselineReport:
    """Produce a baseline snapshot for the selected original Python scope."""
    usage = analyze_scope_usage(scope)
    ext_deps = [u.package for u in usage.external_dependencies]
    complexity = analyze_python_complexity(
        scope.files,
        external_dependency_count=len(ext_deps),
    )

    notes: list[str] = []
    if not scope.files:
        notes.append("No source files provided; complexity indicators are zeroed.")
    if usage.parse_errors:
        notes.append(f"{len(usage.parse_errors)} file(s) had syntax errors during analysis.")
    if baseline_benchmark is not None and baseline_benchmark.data_origin == "synthetic_fixture":
        notes.append("Baseline benchmark comes from a synthetic fixture, not a live measurement.")

    return BaselineReport(
        project_name=scope.project_name,
        source_language=scope.source_language,
        complexity=complexity,
        dependencies=ext_deps,
        baseline_benchmark=baseline_benchmark,
        notes=notes,
    )
