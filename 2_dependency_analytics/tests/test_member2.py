"""Comprehensive tests for Member 2 (Dependency Intelligence & Analytics)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import api
from analytics import (
    analyze_baseline,
    analyze_python_complexity,
    analyze_roi,
    compare_targets,
)
from dependency_engine import (
    HttpSandboxRunner,
    MockSandboxRunner,
    analyze_scope_usage,
    analyze_sources,
    discover_candidates,
    evaluate_compatibility,
    generate_config,
    package_search,
    rank_candidates,
)
from schemas import (
    BenchmarkMetrics,
    CostAssumptions,
    DependencyCandidate,
    ROIPriorities,
    ScopeInput,
    SourceFileInput,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


# ---------------------------------------------------------------------------
# AST Usage Analyzer tests
# ---------------------------------------------------------------------------


def test_usage_analyzer_aliases_chained_calls_and_stdlib_filter() -> None:
    data_src = (FIXTURES_DIR / "sample_data_pipeline.py").read_text(encoding="utf-8")
    http_src = (FIXTURES_DIR / "sample_http_client.py").read_text(encoding="utf-8")

    report = analyze_sources(
        [
            SourceFileInput(path="transactions.py", content=data_src),
            SourceFileInput(path="thumbnails.py", content=http_src),
        ]
    )

    ext_map = {u.package: u for u in report.external_dependencies}
    std_names = {u.package for u in report.stdlib_dependencies}

    assert report.files_analyzed == 2
    assert not report.parse_errors
    assert {"pandas", "numpy", "requests", "pillow"} == set(ext_map.keys())
    assert {"json", "statistics", "io"}.issubset(std_names)

    assert "pd" in ext_map["pandas"].aliases
    assert {"read_csv", "dropna", "groupby", "agg", "reset_index", "to_dict"}.issubset(
        set(ext_map["pandas"].operations)
    )
    assert {"array", "std"}.issubset(set(ext_map["numpy"].operations))
    assert {"get", "raise_for_status"}.issubset(set(ext_map["requests"].operations))
    assert {"open", "convert", "thumbnail", "save"}.issubset(set(ext_map["pillow"].operations))
    assert "Image" not in ext_map["pillow"].operations


def test_usage_analyzer_handles_syntax_error_and_merges_m1_deps() -> None:
    scope = ScopeInput(
        files=[SourceFileInput(path="broken.py", content="def broken(:\n    pass\n")],
        extracted_dependencies=["PyYAML", "os"],
    )
    report = analyze_scope_usage(scope)
    assert len(report.parse_errors) == 1
    assert [u.package for u in report.external_dependencies] == ["pyyaml"]
    assert [u.package for u in report.stdlib_dependencies] == ["os"]


# ---------------------------------------------------------------------------
# Discovery, Compatibility, Ranking & Config tests
# ---------------------------------------------------------------------------


def test_discover_candidates_offline_seed_and_unknown_fallback() -> None:
    rust_cands = discover_candidates("pandas", "rust", use_live_apis=False)
    assert any(c.name == "polars" for c in rust_cands)

    go_cands = discover_candidates("requests", "go", use_live_apis=False)
    assert any(c.name == "net/http" and c.is_stdlib for c in go_cands)

    # Unknown package offline returns empty cleanly without raising.
    assert discover_candidates("obscure_pkg_xyz", "rust", use_live_apis=False) == []


def test_discover_candidates_unknown_package_uses_live_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        package_search,
        "search_crates",
        lambda q, per_page=5: [
            {
                "name": "fake-crate",
                "version": "1.2.3",
                "description": "Mock hit",
                "downloads": 12000,
                "repository_url": "https://github.com/example/fake-crate",
                "homepage_url": None,
                "last_updated": "2026-11-01T00:00:00Z",
            }
        ],
    )
    hits = discover_candidates("my_unlisted_lib", "rust", use_live_apis=True, enable_cache=False)
    assert len(hits) == 1
    assert hits[0].name == "fake-crate"
    assert hits[0].source == "crates_io"


def test_compatibility_synonyms_and_sandbox_runners(monkeypatch: pytest.MonkeyPatch) -> None:
    cand = DependencyCandidate(
        name="polars",
        ecosystem="rust",
        source_package="pandas",
        supported_operations=["read_csv", "drop_nulls", "group_by"],
    )
    compat = evaluate_compatibility(
        cand,
        ["read_csv", "dropna", "groupby", "pivot_table"],
        sandbox_runner=MockSandboxRunner(),
    )
    assert compat.coverage_pct == 75.0
    assert compat.missing_operations == ["pivot_table"]
    assert compat.test_mode == "mock"
    assert compat.compatibility_tests_run == 4

    # HttpSandboxRunner gracefully handles unreachable sandbox.
    def _fail_post(*args, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx.Client, "post", _fail_post)
    resp = HttpSandboxRunner("http://localhost:9999").run(
        # Minimal request object
        __import__("schemas").CompatibilityTestRequest(
            source_package="pandas",
            candidate_package="polars",
            target_language="rust",
            required_operations=["read_csv"],
        )
    )
    assert resp.passed is False
    assert resp.exit_code == -1
    assert resp.mode == "sandbox"


def test_ranking_penalizes_archived_and_generates_configs() -> None:
    active = DependencyCandidate(
        name="polars",
        ecosystem="rust",
        source_package="pandas",
        version="0.46.0",
        license="MIT",
        supported_operations=["read_csv", "groupby"],
    )
    archived = DependencyCandidate(
        name="old_df",
        ecosystem="rust",
        source_package="pandas",
        version="0.1.0",
        license="GPL-3.0",
        archived=True,
        supported_operations=["read_csv", "groupby"],
    )
    rust_mapping = rank_candidates("pandas", "rust", [archived, active], ["read_csv", "groupby"])
    assert rust_mapping.recommended_candidate == "polars"
    assert rust_mapping.candidates[1].score is not None
    assert rust_mapping.candidates[1].score <= 30.0

    cargo = generate_config([rust_mapping], "rust", package_name="demo_app")
    assert cargo.filename == "Cargo.toml"
    assert 'polars = "0.46.0"' in cargo.content

    go_cands = discover_candidates("requests", "go", use_live_apis=False)
    go_http_mapping = rank_candidates("requests", "go", go_cands, ["get", "raise_for_status"])
    go_pd_cands = discover_candidates("pandas", "go", use_live_apis=False)
    go_pd_mapping = rank_candidates("pandas", "go", go_pd_cands, ["read_csv", "groupby"])
    gomod = generate_config([go_http_mapping, go_pd_mapping], "go", package_name="demo_app")
    assert gomod.filename == "go.mod"
    assert "Standard library replacement: requests -> net/http" in gomod.content
    assert "github.com/go-gota/gota" in gomod.content


# ---------------------------------------------------------------------------
# Complexity, Baseline, Comparison & ROI tests
# ---------------------------------------------------------------------------


def test_complexity_and_baseline_analyzer() -> None:
    src = (FIXTURES_DIR / "sample_data_pipeline.py").read_text(encoding="utf-8")
    scope = ScopeInput(project_name="demo", files=[SourceFileInput(path="a.py", content=src)])
    cc = analyze_python_complexity(scope.files, external_dependency_count=2)
    assert cc.function_count == 1
    assert cc.lines_of_code > 15
    assert cc.max_cyclomatic_complexity >= 3

    base = analyze_baseline(scope)
    assert base.dependencies == ["numpy", "pandas"]
    assert base.complexity.external_dependency_count == 2


def test_comparison_disqualifies_faster_failing_target() -> None:
    raw = json.loads((FIXTURES_DIR / "mock_m3_benchmarks.json").read_text(encoding="utf-8"))
    bms = [BenchmarkMetrics.model_validate(item) for item in raw["benchmarks"]]
    comp = compare_targets(bms, project_name="demo_data_service", baseline_language="python")

    assert comp.fastest_overall_target == "cpp"
    assert comp.fastest_valid_target == "rust"
    assert comp.data_origin == "synthetic_fixture"

    cpp_entry = next(t for t in comp.targets if t.target_language == "cpp")
    assert cpp_entry.status == "failed_tests"
    assert cpp_entry.eligible_for_recommendation is False

    rust_entry = next(t for t in comp.targets if t.target_language == "rust")
    assert rust_entry.speedup_vs_baseline == 7.08
    assert rust_entry.ram_reduction_pct == 72.92


def test_comparison_handles_build_failure_and_zero_time() -> None:
    bms = [
        BenchmarkMetrics(target_language="python", execution_time_ms=0.0, peak_ram_mb=0.0),
        BenchmarkMetrics(target_language="rust", build_success=False, execution_time_ms=None),
    ]
    comp = compare_targets(bms, project_name="edge_case")
    rust_entry = next(t for t in comp.targets if t.target_language == "rust")
    assert rust_entry.status == "build_failed"
    assert rust_entry.speedup_vs_baseline is None
    assert rust_entry.ram_reduction_pct is None


def test_roi_supports_retain_python_and_cost_estimates() -> None:
    # Low-gain fixture -> Retain Python
    low_raw = json.loads((FIXTURES_DIR / "mock_m3_low_gain_benchmarks.json").read_text(encoding="utf-8"))
    low_bms = [BenchmarkMetrics.model_validate(item) for item in low_raw["benchmarks"]]
    low_comp = compare_targets(low_bms, project_name="simple_io_script")
    low_roi = analyze_roi(low_comp, priorities=ROIPriorities.from_preset("balanced"))
    assert low_roi.recommendation.retain_original is True
    assert low_roi.recommendation.recommended_target == "python"

    # All candidates failing -> Retain Python
    fail_comp = compare_targets(
        [
            BenchmarkMetrics(target_language="python", execution_time_ms=100.0, tests_total=5, tests_passed=5),
            BenchmarkMetrics(target_language="rust", build_success=False),
            BenchmarkMetrics(target_language="go", tests_total=5, tests_passed=3),
        ]
    )
    fail_roi = analyze_roi(fail_comp)
    assert fail_roi.recommendation.retain_original is True

    # Strong-gain fixture with explicit cost assumptions
    raw = json.loads((FIXTURES_DIR / "mock_m3_benchmarks.json").read_text(encoding="utf-8"))
    bms = [BenchmarkMetrics.model_validate(item) for item in raw["benchmarks"]]
    comp = compare_targets(bms, project_name="demo_data_service")
    roi = analyze_roi(
        comp,
        priorities=ROIPriorities.from_preset("performance_first"),
        cost_assumptions=CostAssumptions(
            monthly_infra_cost_usd=1000.0,
            migrated_component_infra_share=0.5,
            engineering_hourly_rate_usd=50.0,
            estimated_migration_hours={"rust": 40.0, "go": 20.0},
        ),
    )
    assert roi.recommendation.retain_original is False
    assert roi.recommendation.recommended_target == "rust"
    rust_score = next(t for t in roi.targets if t.target_language == "rust")
    assert rust_score.financial_estimate is not None
    assert rust_score.financial_estimate.estimated_migration_cost_usd == 2000.0
    assert rust_score.financial_estimate.estimated_payback_months is not None


# ---------------------------------------------------------------------------
# FastAPI endpoint tests
# ---------------------------------------------------------------------------


def test_fastapi_endpoints() -> None:
    client = TestClient(api.app)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["module"] == "2_dependency_analytics"

    sample_code = (FIXTURES_DIR / "sample_data_pipeline.py").read_text(encoding="utf-8")
    r_an = client.post(
        "/dependencies/analyze",
        json={"project_name": "p", "files": [{"path": "pipeline.py", "content": sample_code}]},
    )
    assert r_an.status_code == 200
    assert {d["package"] for d in r_an.json()["external_dependencies"]} == {"pandas", "numpy"}

    r_rank = client.post(
        "/dependencies/rank",
        json={
            "source_package": "pandas",
            "target_language": "rust",
            "required_operations": ["read_csv", "groupby"],
            "use_live_apis": False,
            "run_compatibility_tests": True,
        },
    )
    assert r_rank.status_code == 200
    assert r_rank.json()["recommended_candidate"] == "polars"

    r_cfg = client.post(
        "/dependencies/config",
        json={
            "mappings": [r_rank.json()],
            "target_language": "rust",
            "package_name": "p",
        },
    )
    assert r_cfg.status_code == 200
    assert "polars" in r_cfg.json()["content"]

    raw_bms = json.loads((FIXTURES_DIR / "mock_m3_benchmarks.json").read_text(encoding="utf-8"))
    r_comp = client.post(
        "/analytics/compare",
        json={"project_name": "demo", "benchmarks": raw_bms["benchmarks"]},
    )
    assert r_comp.status_code == 200
    assert r_comp.json()["fastest_valid_target"] == "rust"

    r_roi = client.post(
        "/analytics/roi",
        json={"comparison": r_comp.json(), "priority_preset": "balanced"},
    )
    assert r_roi.status_code == 200
    assert r_roi.json()["recommendation"]["recommended_target"] in {"rust", "go"}

    r_bad_roi = client.post("/analytics/roi", json={})
    assert r_bad_roi.status_code == 400
