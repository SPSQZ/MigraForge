"""Cross-check Member 2 with the published team examples, without live services."""

import json
import re
from pathlib import Path

import httpx
import pytest
import tomllib
from fastapi.testclient import TestClient

from api import app
from dependency_engine import (
    analyze_sources,
    discover_candidates,
    generate_config,
    rank_candidates,
)
from schemas import SourceFileInput

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def services(monkeypatch):
    blocks = [
        json.loads(block)
        for block in re.findall(
            r"```json\s*(.*?)```", (ROOT / "TEAM_HANDOFF.md").read_text(encoding="utf-8"), re.DOTALL
        )
    ]
    examples = next(b for b in blocks if "analyze_request" in b)
    run = next(b for b in blocks if "workload_id" in b and "results" in b)
    monkeypatch.setenv("M1_BASE_URL", "http://m1")
    monkeypatch.setenv("M3_BASE_URL", "http://m3")
    monkeypatch.delenv("M3_SANDBOX_URL", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def transport(request):
        if str(request.url) == "http://m1/scopes/score-v1":
            return httpx.Response(200, json=examples["scope_response"])
        if str(request.url) == "http://m3/experiments/fixture-01":
            return httpx.Response(200, json=run)
        if str(request.url) == "http://m3/sandbox/compatibility-test":
            body = json.loads(request.content)
            assert body["suite_id"] == "dot-v1"
            if body["target"] == "go":
                assert examples["runner_request"].items() <= body.items()
                return httpx.Response(200, json=examples["runner_response"])
            return httpx.Response(
                200,
                json={
                    "suite_id": "dot-v1",
                    "status": "passed",
                    "passed": 4,
                    "total": 4,
                },
            )
        raise AssertionError(f"Unexpected request {request.url}")

    # Patch only outgoing requests. The FastAPI test client uses its own transport.
    monkeypatch.setattr(
        httpx.HTTPTransport,
        "handle_request",
        lambda self, request: httpx.MockTransport(transport).handle_request(request),
    )
    return examples, run


def test_handoff_from_scope_to_decision(services):
    examples, _ = services
    res = client.post("/dependencies/analyze", json=examples["analyze_request"])
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["files_analyzed"] == 1
    assert payload["external_dependencies"][0]["operations"] == ["dot"]
    rust, go = payload["mappings"]
    assert rust["package"] == "ndarray" and rust["compatibility"] == "passed"
    assert go["package"] == "gonum.org/v1/gonum" and go["compatibility"] == "failed"
    assert go["missing"] == ["unequal_lengths"]
    assert go["manifest"] is None
    assert rust["operation"] == go["operation"] == "numpy.dot"
    for mapping in (rust, go):
        assert client.get("/dependencies/" + mapping["mapping_id"]).json() == mapping
    deps = tomllib.loads(rust["manifest"]["content"])["dependencies"]
    assert deps["ndarray"] == "=" + rust["version"]
    assert client.get("/dependencies/does-not-exist").status_code == 404

    result = client.post("/analytics/compare", json=examples["compare_request"])
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["source"] == "synthetic"
    assert body["eligible"] == ["rust"]
    assert body["speedup"] == {"rust": 2}
    assert "3/4" in body["excluded"]["go"]
    assert body["report"]["data_origin"] == "synthetic_fixture"
    assert body["report"]["targets"][2]["speedup_vs_baseline"] is None
    result = client.post("/analytics/roi", json=examples["roi_request"])
    assert result.status_code == 200, result.text
    assert result.json()["recommendation"] == "rust"
    assert result.json()["payback_months"] is None
    assert result.json()["report"]["weights_used"]["performance"] == 0.45


def test_failed_baseline_blocks_both_endpoints(services):
    examples, run = services
    run["results"][0]["passed"] = 3
    for action in ("compare", "roi"):
        res = client.post("/analytics/" + action, json=examples[action + "_request"])
        assert res.status_code == 409
        assert "baseline" in res.json()["detail"].lower()


@pytest.mark.parametrize(
    "change",
    [
        {"total": 0, "passed": 0},
        {"total": 2, "passed": 2},
        {"timed_out": True},
        {"workload_id": "other"},
        {"runtime_ms": [2, 0, 1]},
        {"runtime_ms": []},
        {"build_ok": False},
        {"status": "failed"},
        {"compatibility": "failed"},
    ],
)
def test_invalid_candidate_cannot_win(services, change):
    examples, run = services
    run["results"][1].update(change)
    report = client.post("/analytics/compare", json=examples["compare_request"]).json()
    assert report["eligible"] == [] and report["speedup"] == {}
    assert report["report"]["fastest_valid_target"] == "python"
    decision = client.post("/analytics/roi", json=examples["roi_request"]).json()
    assert decision["recommendation"] == "python"


def test_service_errors_are_explicit(services, monkeypatch):
    examples, run = services
    run["results"][1]["passed"] = 5
    assert client.post("/analytics/compare", json=examples["compare_request"]).status_code == 502
    run["run_id"] = "another-run"
    assert client.post("/analytics/roi", json=examples["roi_request"]).status_code == 502
    monkeypatch.delenv("M1_BASE_URL")
    monkeypatch.delenv("M3_BASE_URL")
    assert client.post("/dependencies/analyze", json=examples["analyze_request"]).status_code == 503
    assert client.post("/analytics/compare", json=examples["compare_request"]).status_code == 503
    assert client.post("/analytics/roi", json={"run_id": "../other"}).status_code == 422
    res = client.post("/dependencies/analyze", json=examples["scope_response"])
    assert {m["compatibility"] for m in res.json()["mappings"]} == {"unverified"}


def test_normalization_and_financial_inputs():
    baseline = {
        "target_language": "python",
        "tests_passed": 4,
        "tests_total": 4,
        "execution_time_ms": 10,
    }
    rust = dict(baseline, target_language="rust", execution_time_ms=5)
    for action in ("compare", "roi"):
        for rows in ([rust], [baseline, rust, rust]):
            assert client.post("/analytics/" + action, json={"benchmarks": rows}).status_code == 400
    invalid = dict(rust, tests_passed=9)
    assert client.post("/analytics/compare", json={"benchmarks": [baseline, invalid]}).status_code == 422
    costs = {
        "monthly_infra_cost_usd": 100,
        "migrated_component_infra_share": 1,
        "engineering_hourly_rate_usd": 50,
    }
    body = {"benchmarks": [baseline, rust], "cost_assumptions": costs}

    def estimate():
        result = client.post("/analytics/roi", json=body).json()
        row = next(t for t in result["targets"] if t["target_language"] == "rust")
        return row["financial_estimate"]

    assert estimate() is None
    costs.update(
        estimated_migration_hours={"rust": 4},
        annual_maintenance_cost_usd=1200,
        annual_maintenance_delta_pct=10,
    )
    assert estimate()["estimated_payback_months"] == 5
    assert estimate()["estimated_12m_net_usd"] == 280
    costs["annual_maintenance_delta_pct"] = 50
    assert estimate()["estimated_payback_months"] is None
    costs["estimated_migration_hours"]["rust"] = -1
    assert client.post("/analytics/roi", json=body).status_code == 422


def test_offline_archive_and_config_validation():
    mapping = rank_candidates("pandas", "go", discover_candidates("pandas", "go", use_live_apis=False))
    assert next(c for c in mapping.candidates if c.name == "gota").archived
    config = generate_config([mapping], "go")
    assert "github.com/go-gota/gota" not in config.included_packages
    assert " latest" not in config.content
    assert any("archived" in warning for warning in config.warnings)
    for target in ("go", "rust"):
        with pytest.raises(ValueError):
            generate_config([], target, package_name="bad\nname")


def test_call_counts_reassignment_and_local_scope():
    code = """import numpy as np
v = np.array([1]).reshape(1)
v = object()
v.local()
def f(np):
    np.shadowed()
def g():
    return np.dot([1], [2])
"""
    usage = analyze_sources([SourceFileInput(path="calc.py", content=code)]).external_dependencies[0]
    assert usage.call_sites == 3
    assert usage.operations == ["array", "dot", "reshape"]
