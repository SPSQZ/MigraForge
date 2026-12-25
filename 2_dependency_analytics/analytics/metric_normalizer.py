"""Normalization helpers converting raw M3 BenchmarkMetrics into comparable indicators."""

from __future__ import annotations

from math import isfinite

from schemas import (
    BenchmarkMetrics,
    EffortLevel,
    RiskLevel,
    TargetComparisonEntry,
    ValidationStatus,
)


def determine_status(metrics: BenchmarkMetrics) -> tuple[ValidationStatus, list[str]]:
    """Determine validity status and explicit disqualification reasons."""
    reasons: list[str] = []
    if not metrics.build_success:
        reasons.append("Build failed.")
        return "build_failed", reasons

    if metrics.timed_out:
        return "skipped", ["Execution timed out."]
    if metrics.compatibility == "failed":
        return "failed_tests", ["Unresolved dependency compatibility failure."]
    if not metrics.tests_total:
        return "skipped", ["No functional tests ran."]
    if metrics.tests_passed != metrics.tests_total:
        pass_pct = (metrics.tests_passed / metrics.tests_total) * 100.0
        reasons.append(
            f"Functional tests incomplete ({metrics.tests_passed}/{metrics.tests_total} passed, {pass_pct:.1f}%)."
        )
        return "failed_tests", reasons

    if metrics.expected_tests is not None and metrics.tests_total != metrics.expected_tests:
        return "skipped", ["Test count does not match the expected suite."]
    if not metrics.execution_time_ms or metrics.execution_time_ms <= 0:
        return "skipped", ["No positive benchmark time."]
    return "valid", reasons


def _infer_effort(metrics: BenchmarkMetrics, is_baseline: bool) -> EffortLevel:
    if is_baseline:
        return "low"
    if metrics.migration_effort is not None:
        return metrics.migration_effort
    # Heuristic fallback if M3 didn't attach an explicit effort rating.
    cov = metrics.dependency_coverage_pct
    if metrics.repair_attempts >= 3 or (cov is not None and cov < 70):
        return "high"
    if metrics.repair_attempts >= 1 or (cov is not None and cov < 90):
        return "medium"
    return "low"


def _infer_risk(metrics: BenchmarkMetrics, status: ValidationStatus, is_baseline: bool) -> RiskLevel:
    if is_baseline:
        return "low"
    if status != "valid":
        return "high"
    if metrics.integration_risk is not None:
        return metrics.integration_risk
    cov = metrics.dependency_coverage_pct
    if metrics.repair_attempts >= 3 or (cov is not None and cov < 75):
        return "high"
    if metrics.repair_attempts >= 1 or (cov is not None and cov < 90):
        return "medium"
    return "low"


def normalize_target(
    metrics: BenchmarkMetrics,
    baseline: BenchmarkMetrics | None,
) -> TargetComparisonEntry:
    """Normalize one target's raw metrics relative to the baseline target."""
    is_baseline = baseline is not None and metrics.target_language == baseline.target_language
    status, reasons = determine_status(metrics)

    if status == "valid":
        if baseline is None or determine_status(baseline)[0] != "valid":
            status, reasons = "skipped", ["Baseline failed validation."]
        elif metrics.tests_total != baseline.tests_total:
            status, reasons = "skipped", ["Test count differs from baseline."]
        elif metrics.workload_id != baseline.workload_id:
            status, reasons = "skipped", ["Workload differs from baseline."]

    speedup: float | None = None
    if (
        status == "valid"
        and baseline is not None
        and baseline.execution_time_ms is not None
        and baseline.execution_time_ms > 0
        and metrics.execution_time_ms is not None
        and metrics.execution_time_ms > 0
    ):
        ratio = baseline.execution_time_ms / metrics.execution_time_ms
        if isfinite(ratio) and ratio > 0:
            speedup = round(ratio, 2) or ratio
        else:
            status, reasons = "skipped", ["Unusable timing ratio."]

    ram_reduction: float | None = None
    if (
        status == "valid"
        and baseline is not None
        and baseline.peak_ram_mb is not None
        and baseline.peak_ram_mb > 0
        and metrics.peak_ram_mb is not None
    ):
        ram_reduction = round(
            ((baseline.peak_ram_mb - metrics.peak_ram_mb) / baseline.peak_ram_mb) * 100.0, 2
        )
        if not isfinite(ram_reduction):
            ram_reduction = None

    return TargetComparisonEntry(
        target_language=metrics.target_language,
        status=status,
        eligible_for_recommendation=(status == "valid"),
        disqualification_reasons=reasons,
        execution_time_ms=metrics.execution_time_ms,
        speedup_vs_baseline=speedup,
        peak_ram_mb=metrics.peak_ram_mb,
        ram_reduction_pct=ram_reduction,
        avg_cpu_pct=metrics.avg_cpu_pct,
        throughput_ops_per_sec=metrics.throughput_ops_per_sec,
        functional_test_pass_rate_pct=metrics.test_pass_rate_pct,
        dependency_coverage_pct=metrics.dependency_coverage_pct,
        migration_effort=_infer_effort(metrics, is_baseline=is_baseline),
        integration_risk=_infer_risk(metrics, status=status, is_baseline=is_baseline),
        repair_attempts=metrics.repair_attempts,
        lines_of_code=metrics.lines_of_code,
        dependency_count=metrics.dependency_count,
        data_origin=metrics.data_origin,
    )
