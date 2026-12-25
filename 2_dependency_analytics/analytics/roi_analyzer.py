"""Migration ROI scoring engine combining performance, resources, effort, risk, and cost."""

from __future__ import annotations

import math

from schemas import (
    ComparisonReport,
    CostAssumptions,
    FinancialEstimate,
    MigrationROIReport,
    RiskLevel,
    ROIPriorities,
    TargetComparisonEntry,
    TargetROIScore,
)

from .recommendation import build_recommendation

_EFFORT_SCORE = {"low": 90.0, "medium": 60.0, "high": 25.0}
_RISK_SCORE = {"low": 90.0, "medium": 60.0, "high": 25.0}
_BLAST_PENALTY = {"low": 0.0, "medium": 8.0, "high": 18.0}


def _performance_score(entry: TargetComparisonEntry) -> float:
    """Map speedup vs baseline onto a smooth 0-100 scale (1.0x -> ~45, 5x -> ~85, 8x+ -> ~95-100)."""
    sp = entry.speedup_vs_baseline
    if sp is None or sp <= 0:
        return 50.0
    if sp <= 1.0:
        return round(max(10.0, 45.0 * sp), 2)
    return round(min(100.0, 45.0 + (math.log2(sp) / 3.0) * 50.0), 2)


def _resource_score(entry: TargetComparisonEntry) -> float:
    """Score RAM reduction relative to baseline (0% -> 50, 70% reduction -> ~92)."""
    red = entry.ram_reduction_pct
    if red is None:
        return 50.0
    return round(max(5.0, min(100.0, 50.0 + red * 0.6)), 2)


def _code_quality_score(entry: TargetComparisonEntry, baseline_loc: int | None) -> float:
    """Mildly reward lower repair churn and manageable code-size growth."""
    score = 80.0 - min(30.0, entry.repair_attempts * 8.0)
    if baseline_loc and baseline_loc > 0 and entry.lines_of_code:
        ratio = entry.lines_of_code / baseline_loc
        if ratio > 2.5:
            score -= 15.0
        elif ratio > 1.8:
            score -= 7.0
    return round(max(10.0, min(100.0, score)), 2)


def _dependency_score(entry: TargetComparisonEntry, is_baseline: bool) -> float:
    if is_baseline:
        return 100.0
    if entry.dependency_coverage_pct is not None:
        return round(max(0.0, min(100.0, entry.dependency_coverage_pct)), 2)
    return 60.0


def _effort_score(entry: TargetComparisonEntry, is_baseline: bool, affected_components: int) -> float:
    if is_baseline:
        return 100.0
    base = _EFFORT_SCORE.get(entry.migration_effort, 60.0)
    blast_drag = min(20.0, affected_components * 2.5)
    return round(max(5.0, base - blast_drag), 2)


def _risk_score(
    entry: TargetComparisonEntry,
    is_baseline: bool,
    blast_radius_risk: RiskLevel,
) -> float:
    if is_baseline:
        return 95.0
    if not entry.eligible_for_recommendation:
        return 5.0
    base = _RISK_SCORE.get(entry.integration_risk, 60.0)
    penalty = _BLAST_PENALTY.get(blast_radius_risk, 0.0)
    return round(max(5.0, base - penalty), 2)


def _financial_estimate(
    entry: TargetComparisonEntry,
    is_baseline: bool,
    cost_assumptions: CostAssumptions | None,
) -> tuple[float, FinancialEstimate | None]:
    if (
        is_baseline
        or not entry.eligible_for_recommendation
        or cost_assumptions is None
        or cost_assumptions.monthly_infra_cost_usd is None
        or cost_assumptions.migrated_component_infra_share is None
        or cost_assumptions.engineering_hourly_rate_usd is None
        or entry.target_language not in cost_assumptions.estimated_migration_hours
        or (
            cost_assumptions.annual_maintenance_delta_pct != 0
            and cost_assumptions.annual_maintenance_cost_usd is None
        )
    ):
        return 50.0, None

    hours = cost_assumptions.estimated_migration_hours[entry.target_language]
    mig_cost = hours * cost_assumptions.engineering_hourly_rate_usd
    component_infra = (
        cost_assumptions.monthly_infra_cost_usd * cost_assumptions.migrated_component_infra_share
    )

    # Include regressions as well as improvements in the runtime/RAM proxy.
    savings_fractions: list[float] = []
    if entry.speedup_vs_baseline and entry.speedup_vs_baseline > 0:
        savings_fractions.append(1.0 - (1.0 / entry.speedup_vs_baseline))
    if entry.ram_reduction_pct is not None:
        savings_fractions.append(entry.ram_reduction_pct / 100.0)
    raw_frac = sum(savings_fractions) / len(savings_fractions) if savings_fractions else 0.0
    # Cap estimated savings at 80% because I/O, overhead, and baseline services remain.
    savings_frac = min(0.80, raw_frac)

    monthly_savings = component_infra * savings_frac
    annual_delta = (
        (cost_assumptions.annual_maintenance_cost_usd or 0)
        * cost_assumptions.annual_maintenance_delta_pct
        / 100
    )
    net_monthly = monthly_savings - annual_delta / 12
    net_12m = net_monthly * 12 - mig_cost
    payback = mig_cost / net_monthly if net_monthly > 0 else None

    if payback is None:
        fin_score = 20.0
    elif payback <= 6:
        fin_score = 95.0
    elif payback <= 12:
        fin_score = 80.0
    elif payback <= 24:
        fin_score = 60.0
    elif payback <= 36:
        fin_score = 40.0
    else:
        fin_score = 25.0

    est = FinancialEstimate(
        estimated_migration_cost_usd=round(mig_cost, 2),
        estimated_monthly_infra_savings_usd=round(monthly_savings, 2),
        estimated_monthly_net_savings_usd=round(net_monthly, 2),
        estimated_payback_months=round(payback, 1) if payback is not None else None,
        estimated_12m_net_usd=round(net_12m, 2),
        assumptions_used={
            "monthly_infra_cost_usd": cost_assumptions.monthly_infra_cost_usd,
            "migrated_component_infra_share": cost_assumptions.migrated_component_infra_share,
            "engineering_hourly_rate_usd": cost_assumptions.engineering_hourly_rate_usd,
            "estimated_hours": hours,
            "annual_maintenance_delta_usd": round(annual_delta, 2),
            "method": "Mean runtime and RAM savings fraction, capped at 80%.",
            "savings_fraction_capped": round(savings_frac, 3),
        },
    )
    return fin_score, est


def analyze_roi(
    comparison: ComparisonReport,
    *,
    priorities: ROIPriorities | None = None,
    cost_assumptions: CostAssumptions | None = None,
    affected_components_count: int = 0,
    blast_radius_risk: RiskLevel = "low",
    retain_threshold_margin: float = 5.0,
) -> MigrationROIReport:
    """Compute weighted ROI scores and a final recommendation (allowing Retain original)."""
    weights = (priorities or ROIPriorities()).normalized()
    baseline_entry = next(
        (t for t in comparison.targets if t.target_language == comparison.baseline_language),
        None,
    )
    if comparison.blocked or baseline_entry is None or not baseline_entry.eligible_for_recommendation:
        raise ValueError("A valid baseline is required before making a recommendation.")
    if len({row.target_language for row in comparison.targets}) != len(comparison.targets):
        raise ValueError("Duplicate languages in comparison.")
    for row in comparison.targets:
        if row.eligible_for_recommendation and (
            row.status != "valid"
            or row.disqualification_reasons
            or row.functional_test_pass_rate_pct != 100
            or not row.execution_time_ms
            or row.execution_time_ms <= 0
            or not row.speedup_vs_baseline
            or row.speedup_vs_baseline <= 0
        ):
            raise ValueError(f"Inconsistent validation evidence for {row.target_language}.")
    baseline_loc = baseline_entry.lines_of_code

    target_scores: list[TargetROIScore] = []
    for entry in comparison.targets:
        is_baseline = entry.target_language == comparison.baseline_language
        fin_score, fin_est = _financial_estimate(entry, is_baseline, cost_assumptions)

        cats = {
            "performance": _performance_score(entry),
            "resources": _resource_score(entry),
            "code_quality": _code_quality_score(entry, baseline_loc),
            "dependencies": _dependency_score(entry, is_baseline),
            "effort": _effort_score(entry, is_baseline, affected_components_count),
            "risk": _risk_score(entry, is_baseline, blast_radius_risk),
            "financial": round(fin_score, 2),
        }

        overall = sum(cats[k] * weights[k] for k in weights)
        if not entry.eligible_for_recommendation:
            # Keep disqualified candidates clearly capped below valid alternatives.
            overall = min(overall, 35.0)

        strengths: list[str] = []
        risks: list[str] = []
        if not is_baseline and entry.speedup_vs_baseline and entry.speedup_vs_baseline >= 2.0:
            strengths.append(
                f"{entry.speedup_vs_baseline:.2f}x faster than {comparison.baseline_language}."
            )
        if not is_baseline and entry.ram_reduction_pct and entry.ram_reduction_pct >= 25.0:
            strengths.append(f"{entry.ram_reduction_pct:.1f}% lower peak RAM.")
        if entry.migration_effort == "low" and not is_baseline:
            strengths.append("Low estimated migration effort.")
        if entry.dependency_coverage_pct is not None and entry.dependency_coverage_pct >= 90:
            strengths.append(f"High dependency coverage ({entry.dependency_coverage_pct:.0f}%).")
        if is_baseline:
            strengths.append("Zero migration cost, full existing compatibility, and lowest risk.")

        if not entry.eligible_for_recommendation:
            risks.extend(entry.disqualification_reasons)
        elif not is_baseline:
            if entry.dependency_coverage_pct is not None and entry.dependency_coverage_pct < 85:
                risks.append(f"Partial dependency coverage ({entry.dependency_coverage_pct:.0f}%).")
            if entry.integration_risk == "high":
                risks.append("High integration risk.")
            if entry.repair_attempts >= 2:
                risks.append(f"Needed {entry.repair_attempts} AI repair attempts to pass.")
            if blast_radius_risk == "high":
                risks.append("High upstream blast radius from static dependency analysis.")

        target_scores.append(
            TargetROIScore(
                target_language=entry.target_language,
                status=entry.status,
                eligible=entry.eligible_for_recommendation,
                overall_score=round(max(0.0, min(100.0, overall)), 2),
                category_scores=cats,
                financial_estimate=fin_est,
                strengths=strengths,
                risks=risks,
            )
        )

    target_scores.sort(key=lambda t: (t.eligible, t.overall_score), reverse=True)

    warnings = list(comparison.warnings)
    if any(
        t.eligible and t.target_language != comparison.baseline_language and t.financial_estimate is None
        for t in target_scores
    ):
        warnings.append(
            "Missing cost or effort assumptions. Unknown financial scores use a neutral 50/100."
        )

    recommendation = build_recommendation(
        comparison=comparison,
        scored_targets=target_scores,
        retain_threshold_margin=retain_threshold_margin,
    )

    return MigrationROIReport(
        project_name=comparison.project_name,
        baseline_language=comparison.baseline_language,
        weights_used={k: round(v, 4) for k, v in weights.items()},
        retain_threshold_margin=retain_threshold_margin,
        targets=target_scores,
        recommendation=recommendation,
        data_origin=comparison.data_origin,
        warnings=warnings,
    )
