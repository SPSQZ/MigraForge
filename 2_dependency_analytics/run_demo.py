"""Standalone end-to-end demo for Member 2 (Dependency Intelligence & Analytics).

Run from inside 2_dependency_analytics/:
  python run_demo.py         # fast offline mode using seed catalog & mock fixtures
  python run_demo.py --live  # also enrich candidates from crates.io, Go proxy, and GitHub API
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from analytics import analyze_baseline, analyze_roi, compare_targets
from dependency_engine import (
    MockSandboxRunner,
    analyze_scope_usage,
    discover_candidates,
    generate_config,
    rank_candidates,
)
from schemas import (
    BenchmarkMetrics,
    CostAssumptions,
    ROIPriorities,
    ScopeInput,
    SourceFileInput,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def load_demo_scope() -> ScopeInput:
    raw = json.loads((FIXTURES_DIR / "mock_m1_scope.json").read_text(encoding="utf-8"))
    files = []
    for item in raw.get("files", []):
        content = (FIXTURES_DIR / item["file_ref"]).read_text(encoding="utf-8")
        files.append(SourceFileInput(path=item["path"], content=content))
    return ScopeInput(
        project_name=raw["project_name"],
        source_language=raw["source_language"],
        target_languages=raw["target_languages"],
        files=files,
        extracted_dependencies=raw.get("extracted_dependencies", []),
        affected_components=raw.get("affected_components", []),
        blast_radius_risk=raw.get("blast_radius_risk", "low"),
    )


def load_benchmarks(filename: str) -> tuple[str, list[BenchmarkMetrics]]:
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    bms = [BenchmarkMetrics.model_validate(item) for item in raw["benchmarks"]]
    return raw["project_name"], bms


def main() -> None:
    parser = argparse.ArgumentParser(description="Run standalone Member 2 demo.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Enrich seed candidates with live crates.io, Go proxy, and GitHub metadata.",
    )
    args = parser.parse_args()

    print("=== 1. AST Dependency Usage Analysis ===")
    scope = load_demo_scope()
    usage = analyze_scope_usage(scope)
    print(f"Files analyzed: {usage.files_analyzed}")
    for dep in usage.external_dependencies:
        print(f"  - {dep.package} (aliases={dep.aliases}, ops={dep.operations})")
    print(f"Stdlib ignored: {[d.package for d in usage.stdlib_dependencies]}\n")

    print("=== 2. Dependency Discovery & Ranking (MockSandboxRunner) ===")
    runner = MockSandboxRunner()
    rust_mappings = []
    go_mappings = []
    for dep in usage.external_dependencies:
        for target in ("rust", "go"):
            cands = discover_candidates(
                dep.package,
                target,
                use_live_apis=args.live,
                max_candidates=3,
            )
            mapping = rank_candidates(
                dep.package,
                target,
                cands,
                required_operations=dep.operations,
                sandbox_runner=runner,
            )
            top = next((c for c in mapping.candidates if c.name == mapping.recommended_candidate), None)
            if top:
                print(
                    f"  {dep.package:8s} -> {target:4s}: {top.name:14s} "
                    f"score={top.score:5.1f}  cov={top.compatibility.coverage_pct:5.1f}%  "
                    f"ver={top.version or 'n/a'}  src={top.source}  {top.compatibility.verification}"
                )
            else:
                print(f"  {dep.package:8s} -> {target:4s}: no suitable candidate")
            if target == "rust":
                rust_mappings.append(mapping)
            else:
                go_mappings.append(mapping)
    print()

    print("=== 3. Generated Config Snippets ===")
    cargo = generate_config(rust_mappings, "rust", package_name=scope.project_name)
    gomod = generate_config(go_mappings, "go", package_name=scope.project_name)
    print(f"--- {cargo.filename} ---")
    print(cargo.content.strip())
    print(f"--- {gomod.filename} ---")
    print(gomod.content.strip())
    print()

    print("=== 4. Baseline Complexity ===")
    proj, benchmarks = load_benchmarks("mock_m3_benchmarks.json")
    baseline_bm = next(b for b in benchmarks if b.target_language == "python")
    baseline = analyze_baseline(scope, baseline_benchmark=baseline_bm)
    cc = baseline.complexity
    print(
        f"LOC={cc.lines_of_code}, functions={cc.function_count}, "
        f"avg_CC={cc.avg_cyclomatic_complexity}, max_CC={cc.max_cyclomatic_complexity}, "
        f"ext_deps={cc.external_dependency_count}, maintainability={cc.maintainability_indicator}\n"
    )

    print("=== 5. Multi-Target Comparison (SYNTHETIC FIXTURE) ===")
    comp = compare_targets(benchmarks, project_name=proj, baseline_language="python")
    print(f"{'Target':<8} {'Status':<13} {'Time(ms)':>9} {'Speedup':>8} {'RAM(MB)':>8} {'Tests%':>7} {'Cov%':>6}")
    for t in comp.targets:
        sp = f"{t.speedup_vs_baseline:.2f}x" if t.speedup_vs_baseline is not None else "-"
        tp = f"{t.functional_test_pass_rate_pct:.0f}%" if t.functional_test_pass_rate_pct is not None else "-"
        cv = f"{t.dependency_coverage_pct:.0f}%" if t.dependency_coverage_pct is not None else "-"
        runtime = f"{t.execution_time_ms:.1f}" if t.execution_time_ms is not None else "-"
        ram = f"{t.peak_ram_mb:.1f}" if t.peak_ram_mb is not None else "-"
        print(
            f"{t.target_language:<8} {t.status:<13} {runtime:>9} "
            f"{sp:>8} {ram:>8} {tp:>7} {cv:>6}"
        )
    print(f"Fastest overall: {comp.fastest_overall_target} | Fastest valid: {comp.fastest_valid_target}")
    for w in comp.warnings:
        print(f"  [!] {w}")
    print()

    print("=== 6. ROI Recommendation (Balanced + Low-Risk + Cost Assumptions) ===")
    costs = CostAssumptions(
        monthly_infra_cost_usd=1200.0,
        migrated_component_infra_share=0.6,
        engineering_hourly_rate_usd=60.0,
        estimated_migration_hours={"rust": 40.0, "go": 24.0, "cpp": 64.0},
    )
    for preset in ("balanced", "low_risk"):
        roi = analyze_roi(
            comp,
            priorities=ROIPriorities.from_preset(preset),  # type: ignore[arg-type]
            cost_assumptions=costs,
            affected_components_count=len(scope.affected_components),
            blast_radius_risk=scope.blast_radius_risk,
        )
        print(f"  Preset '{preset}': {roi.recommendation.headline}")
        for t in roi.targets:
            payback = (
                f", payback~{t.financial_estimate.estimated_payback_months}mo"
                if (t.financial_estimate and t.financial_estimate.estimated_payback_months is not None)
                else ""
            )
            print(f"    - {t.target_language:<6} score={t.overall_score:5.1f} eligible={t.eligible}{payback}")

    print("\n=== 7. Low-Gain Scenario (Retain Original Check) ===")
    low_proj, low_bms = load_benchmarks("mock_m3_low_gain_benchmarks.json")
    low_comp = compare_targets(low_bms, project_name=low_proj, baseline_language="python")
    low_roi = analyze_roi(low_comp, priorities=ROIPriorities.from_preset("balanced"))
    print(f"  Result: {low_roi.recommendation.headline} (retain_original={low_roi.recommendation.retain_original})")


if __name__ == "__main__":
    main()
