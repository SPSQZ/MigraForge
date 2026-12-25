"""Transparent weighted ranking for candidate replacement libraries."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from schemas import (
    DependencyCandidate,
    DependencyMapping,
    ScoreBreakdown,
    TargetLanguage,
)

from .compatibility import SandboxRunner, evaluate_compatibility

_PERMISSIVE_LICENSES = {
    "mit",
    "apache-2.0",
    "bsd-2-clause",
    "bsd-3-clause",
    "isc",
    "mpl-2.0",
    "unlicense",
}
_EFFORT_SCORE = {"low": 90.0, "medium": 65.0, "high": 35.0}


def _license_score(license_name: str | None) -> float:
    if not license_name:
        return 50.0
    lower = license_name.lower()
    if any(tok in lower for tok in _PERMISSIVE_LICENSES):
        return 95.0
    if "lgpl" in lower:
        return 70.0
    if "gpl" in lower or "agpl" in lower:
        return 35.0
    return 60.0


def _maintenance_score(candidate: DependencyCandidate) -> float:
    if candidate.archived:
        return 10.0
    if candidate.is_stdlib:
        return 98.0
    if not candidate.last_updated:
        return 60.0
    try:
        iso = candidate.last_updated.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_days = max(0, (datetime.now(timezone.utc) - dt).days)
    except ValueError:
        return 60.0

    if age_days <= 90:
        return 95.0
    if age_days <= 365:
        return 80.0
    if age_days <= 730:
        return 60.0
    return 35.0


def _community_score(candidate: DependencyCandidate) -> float:
    if candidate.is_stdlib:
        return 95.0
    signals: list[float] = []
    if candidate.stars is not None and candidate.stars >= 0:
        # Log-scale so 100 stars ~50, 1k ~75, 10k+ ~95-100.
        signals.append(min(100.0, max(10.0, (math.log10(candidate.stars + 1) / 4.2) * 100.0)))
    if candidate.downloads is not None and candidate.downloads >= 0:
        signals.append(min(100.0, max(10.0, (math.log10(candidate.downloads + 1) / 7.5) * 100.0)))
    if not signals:
        return 65.0 if candidate.source == "seed" else 50.0
    return round(sum(signals) / len(signals), 2)


def rank_candidates(
    source_package: str,
    target_language: TargetLanguage,
    candidates: list[DependencyCandidate],
    required_operations: list[str] | None = None,
    *,
    sandbox_runner: SandboxRunner | None = None,
) -> DependencyMapping:
    """Evaluate compatibility, score, and rank candidates for one dependency mapping."""
    req_ops = list(required_operations or [])
    scored: list[DependencyCandidate] = []

    for raw in candidates:
        cand = raw.model_copy(deep=True)
        compat = evaluate_compatibility(cand, req_ops, sandbox_runner=sandbox_runner)
        cand.compatibility = compat

        func_score = compat.coverage_pct
        maint_score = _maintenance_score(cand)
        comm_score = _community_score(cand)
        lic_score = _license_score(cand.license)
        effort_score = _EFFORT_SCORE.get(cand.integration_effort, 60.0)
        test_score = compat.test_pass_rate_pct if compat.verification != "unverified" else None

        if test_score is not None:
            total = (
                func_score * 0.35
                + test_score * 0.20
                + maint_score * 0.15
                + comm_score * 0.10
                + lic_score * 0.10
                + effort_score * 0.10
            )
        else:
            total = (
                func_score * 0.45
                + maint_score * 0.20
                + comm_score * 0.10
                + lic_score * 0.10
                + effort_score * 0.15
            )

        if cand.archived:
            total = min(total, 30.0)

        cand.score = round(max(0.0, min(100.0, total)), 2)
        cand.score_breakdown = ScoreBreakdown(
            functionality=round(func_score, 2),
            maintenance=round(maint_score, 2),
            community=round(comm_score, 2),
            license=round(lic_score, 2),
            integration_ease=round(effort_score, 2),
            compatibility_tests=round(test_score, 2) if test_score is not None else None,
        )

        pros: list[str] = []
        cons: list[str] = []
        if compat.coverage_pct >= 90:
            pros.append(f"High operation coverage ({compat.coverage_pct:.0f}%).")
        elif compat.missing_operations:
            cons.append(f"Unmapped operations: {', '.join(compat.missing_operations)}.")
        if cand.is_stdlib:
            pros.append("Standard library package (zero external dependency).")
        if lic_score >= 90:
            pros.append(f"Permissive license ({cand.license}).")
        elif lic_score <= 40:
            cons.append(f"Copyleft/restrictive license ({cand.license}).")
        if cand.integration_effort == "low":
            pros.append("Low integration effort.")
        elif cand.integration_effort == "high":
            cons.append("High integration effort.")
        if cand.archived:
            cons.append("Upstream repository is archived.")
        if compat.verification == "failed":
            cons.append("Sandbox compatibility failed. Resolve the failure before use.")
        cons.extend(cand.caveats)

        cand.pros = pros
        cand.cons = list(dict.fromkeys(cons))
        scored.append(cand)

    scored.sort(
        key=lambda c: (c.score or 0.0, c.compatibility.coverage_pct if c.compatibility else 0.0),
        reverse=True,
    )
    top = next(
        (
            c
            for c in scored
            if not c.archived and c.compatibility and c.compatibility.verification != "failed"
        ),
        None,
    )

    return DependencyMapping(
        source_package=source_package.strip().lower(),
        target_language=target_language,
        required_operations=req_ops,
        candidates=scored,
        recommended_candidate=top.name if top else None,
        recommended_coverage_pct=(
            top.compatibility.coverage_pct if (top and top.compatibility) else 0.0
        ),
    )
