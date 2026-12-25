"""Multi-target comparison builder with strict functional-validation gating."""

from __future__ import annotations

from schemas import BenchmarkMetrics, ComparisonReport, DataOrigin, TargetLanguage

from .metric_normalizer import normalize_target

_EFFORT_ORDER = {"low": 0, "medium": 1, "high": 2}


def _aggregate_origin(benchmarks: list[BenchmarkMetrics]) -> DataOrigin:
    origins = {b.data_origin for b in benchmarks}
    if "synthetic_fixture" in origins:
        return "synthetic_fixture"
    if "estimated" in origins:
        return "estimated"
    if "replayed" in origins:
        return "replayed"
    return "measured"


def compare_targets(
    benchmarks: list[BenchmarkMetrics],
    *,
    project_name: str = "unnamed_project",
    baseline_language: TargetLanguage = "python",
) -> ComparisonReport:
    """Build a normalized side-by-side comparison across baseline and candidate targets."""
    if not benchmarks:
        raise ValueError("At least one BenchmarkMetrics entry is required for comparison.")

    by_language = {b.target_language: b for b in benchmarks}
    if len(by_language) != len(benchmarks):
        raise ValueError("Provide exactly one benchmark per language.")
    if baseline_language not in by_language:
        raise ValueError(f"Missing required {baseline_language} baseline.")
    baseline = by_language[baseline_language]
    entries = [normalize_target(b, baseline=baseline) for b in benchmarks]

    warnings: list[str] = []
    blocked = not next(
        e for e in entries if e.target_language == baseline_language
    ).eligible_for_recommendation
    if blocked:
        warnings.append("Comparison blocked. Re-run the baseline before choosing a target.")
    origin = _aggregate_origin(benchmarks)
    if origin == "synthetic_fixture":
        warnings.append(
            "One or more benchmark entries are synthetic fixtures, not measured runtime results."
        )

    # Keep the raw fastest time for diagnostics only, including failed tests.
    all_with_time = [
        e
        for e in entries
        if not blocked
        and e.status in {"valid", "failed_tests"}
        and e.execution_time_ms is not None
        and e.execution_time_ms > 0
        and by_language[e.target_language].workload_id == baseline.workload_id
    ]
    fastest_overall = (
        min(all_with_time, key=lambda e: e.execution_time_ms).target_language  # type: ignore[arg-type]
        if all_with_time
        else None
    )

    valid_entries = [e for e in entries if e.eligible_for_recommendation]
    valid_with_time = [
        e for e in valid_entries if e.execution_time_ms is not None and e.execution_time_ms > 0
    ]
    fastest_valid = (
        min(valid_with_time, key=lambda e: e.execution_time_ms).target_language  # type: ignore[arg-type]
        if valid_with_time
        else None
    )

    valid_with_ram = [e for e in valid_entries if e.peak_ram_mb is not None]
    lowest_ram_valid = (
        min(valid_with_ram, key=lambda e: e.peak_ram_mb).target_language  # type: ignore[arg-type]
        if valid_with_ram
        else None
    )

    non_baseline_valid = [e for e in valid_entries if e.target_language != baseline.target_language]
    lowest_effort_valid = (
        min(
            non_baseline_valid,
            key=lambda e: (_EFFORT_ORDER[e.migration_effort], e.repair_attempts),
        ).target_language
        if non_baseline_valid
        else (
            baseline.target_language
            if baseline.target_language in {e.target_language for e in valid_entries}
            else None
        )
    )

    for entry in entries:
        if not entry.eligible_for_recommendation:
            reason_txt = " ".join(entry.disqualification_reasons)
            warnings.append(
                f"Target '{entry.target_language}' is disqualified from winning: {reason_txt}"
            )
    if fastest_overall and fastest_valid and fastest_overall != fastest_valid:
        warnings.append(
            f"'{fastest_overall}' failed validation despite its raw time. '{fastest_valid}' is the fastest valid target."
        )

    return ComparisonReport(
        project_name=project_name,
        blocked=blocked,
        baseline_language=baseline.target_language,
        targets=entries,
        fastest_valid_target=fastest_valid,
        lowest_ram_valid_target=lowest_ram_valid,
        lowest_effort_valid_target=lowest_effort_valid,
        fastest_overall_target=fastest_overall,
        warnings=warnings,
        data_origin=origin,
    )
