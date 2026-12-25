"""Deterministic recommendation builder with clear rationale and Retain-original support."""

from __future__ import annotations

from schemas import ComparisonReport, RecommendationSummary, TargetROIScore


def build_recommendation(
    comparison: ComparisonReport,
    scored_targets: list[TargetROIScore],
    retain_threshold_margin: float = 5.0,
) -> RecommendationSummary:
    """Select the recommended target (or retain the baseline) with transparent reasoning."""
    baseline_lang = comparison.baseline_language
    baseline_score = next((t for t in scored_targets if t.target_language == baseline_lang), None)
    valid_candidates = [
        t for t in scored_targets if t.eligible and t.target_language != baseline_lang
    ]
    disqualified = [t for t in scored_targets if not t.eligible]

    caveats: list[str] = []
    if comparison.data_origin == "synthetic_fixture":
        caveats.append("Based on synthetic fixture benchmarks — re-run with live sandbox data before deciding.")
    for bad in disqualified:
        caveats.append(
            f"{bad.target_language.upper()} was excluded from winning because it failed validation ({bad.status})."
        )

    # Case 1: No valid candidate exists -> retain original.
    if not valid_candidates:
        headline = f"Retain {baseline_lang.capitalize()} because no migration candidate passed validation."
        rationale = [
            "No alternative produced a complete, valid benchmark."
        ]
        return RecommendationSummary(
            recommended_target=baseline_lang,
            retain_original=True,
            confidence="high" if comparison.data_origin == "measured" else "low",
            headline=headline,
            rationale=rationale,
            caveats=caveats,
            explanation=f"{headline} Keeping {baseline_lang} avoids shipping regressions while alternatives are fixed.",
        )

    best_candidate = valid_candidates[0]
    best_entry = next(
        (e for e in comparison.targets if e.target_language == best_candidate.target_language),
        None,
    )

    # Case 2: Best candidate doesn't beat baseline by at least retain_threshold_margin -> retain original.
    if baseline_score is not None:
        margin = best_candidate.overall_score - baseline_score.overall_score
        if margin < retain_threshold_margin:
            headline = (
                f"Retain {baseline_lang.capitalize()} because gains from {best_candidate.target_language.upper()} "
                f"do not clear the {retain_threshold_margin:.1f}-point switching threshold."
            )
            rationale = [
                (
                    f"{best_candidate.target_language.upper()} scored {best_candidate.overall_score:.1f} vs "
                    f"{baseline_lang.capitalize()} at {baseline_score.overall_score:.1f} (margin: {margin:+.1f} pts)."
                ),
                "Retaining the existing stack avoids migration effort and integration risk.",
            ]
            if best_entry and best_entry.speedup_vs_baseline is not None:
                rationale.append(
                    f"Measured/reported speedup was only {best_entry.speedup_vs_baseline:.2f}x."
                )
            return RecommendationSummary(
                recommended_target=baseline_lang,
                retain_original=True,
                confidence="medium",
                headline=headline,
                rationale=rationale,
                caveats=caveats,
                explanation=(
                    f"{headline} Keep {baseline_lang} unless your priorities shift more heavily toward "
                    f"performance or resource usage."
                ),
            )
    else:
        margin = 10.0

    # Case 3: Valid migration candidate wins clearly.
    runner_up_gap = (
        best_candidate.overall_score - valid_candidates[1].overall_score
        if len(valid_candidates) >= 2
        else margin
    )
    confidence = "high" if runner_up_gap >= 8.0 and comparison.data_origin == "measured" else (
        "medium" if runner_up_gap >= 4.0 else "low"
    )

    rationale = list(best_candidate.strengths)
    if baseline_score is not None:
        rationale.append(
            f"Scored {best_candidate.overall_score:.1f} vs {baseline_lang.capitalize()} baseline "
            f"at {baseline_score.overall_score:.1f} (+{best_candidate.overall_score - baseline_score.overall_score:.1f} pts)."
        )
    if best_candidate.financial_estimate and best_candidate.financial_estimate.estimated_payback_months is not None:
        rationale.append(
            f"Estimated payback: ~{best_candidate.financial_estimate.estimated_payback_months:.1f} months "
            "(based on provided cost assumptions)."
        )
    if len(valid_candidates) >= 2:
        second = valid_candidates[1]
        rationale.append(
            f"Beat {second.target_language.upper()} ({second.overall_score:.1f}) by {runner_up_gap:.1f} points."
        )

    headline = (
        f"Migrate selected scope to {best_candidate.target_language.upper()} "
        f"(ROI score: {best_candidate.overall_score:.1f}/100)."
    )
    caveats.extend(best_candidate.risks)
    explanation = (
        f"{headline} {best_candidate.target_language.upper()} passed functional validation and "
        f"delivered the strongest balance under your current priority weights."
    )
    return RecommendationSummary(
        recommended_target=best_candidate.target_language,
        retain_original=False,
        confidence=confidence,
        headline=headline,
        rationale=rationale,
        caveats=list(dict.fromkeys(caveats)),
        explanation=explanation,
    )
