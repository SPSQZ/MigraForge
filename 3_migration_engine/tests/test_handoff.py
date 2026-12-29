from __future__ import annotations

import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.handoff_engine import HandoffEngine
from app.handoff_main import create_app
from app.handoff_schemas import RunnerRequest
from app.handoff_store import HandoffStore
from app.suite_executor import CompatibilityRunner, SuiteRun, execute_suite


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'runs.db'}",
        artifacts_dir=tmp_path / "artifacts",
        workspace_dir=tmp_path / "workspaces",
        mock_llm=True,
        mock_sandbox=False,
        sandbox_backend="docker",
        sandbox_memory_mb=1024,
        sandbox_cpus=2,
        sandbox_pids_limit=256,
    )


def _docker_images_present() -> bool:
    try:
        import docker

        client = docker.from_env()
        tags = {tag for img in client.images.list() for tag in img.tags}
        return {"migration-engine-python:latest", "migration-engine-rust:latest", "migration-engine-go:latest"} <= tags
    except Exception:
        return False


def _pkg(target: str) -> str:
    return {"python": "numpy", "rust": "ndarray", "go": "gonum.org/v1/gonum"}[target]


def _wait(client: TestClient, run_id: str) -> dict:
    for _ in range(360):
        detail = client.get(f"/experiments/{run_id}/detail")
        if detail.status_code == 200 and detail.json().get("status") in {"completed", "failed", "blocked_baseline_failed"}:
            return detail.json()
        time.sleep(0.25)
    raise AssertionError("run did not finish")


@pytest.fixture(scope="module")
def docker_ready() -> None:
    if not _docker_images_present():
        pytest.skip("migration-engine Docker images not built")


def test_runner_unguarded_repair_and_suite_api(tmp_path: Path, docker_ready: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("M2_BASE_URL", "http://127.0.0.1:9")
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    suite = client.get("/runner/suites/dot-v1")
    assert suite.status_code == 200
    assert suite.json()["expected_tests"] == 4
    assert client.get("/runner/suites/missing").status_code == 404

    runner = CompatibilityRunner(app.state.settings)
    assert runner.run(RunnerRequest(target="python", package="numpy", timeout_s=30)).model_dump() == {
        "suite_id": "dot-v1", "status": "passed", "passed": 4, "total": 4, "failed_cases": []
    }
    for target in ("rust", "go"):
        initial = runner.run(RunnerRequest(target=target, package=_pkg(target), timeout_s=30))
        assert initial.status == "failed"
        assert initial.passed == 3 and initial.total == 4
        assert initial.failed_cases == ["unequal_lengths"]
        repaired = runner.run(RunnerRequest(target=target, package=_pkg(target), timeout_s=30, guard_lengths=True))
        assert repaired.status == "passed" and repaired.passed == 4


def test_experiment_flow_events_and_export(tmp_path: Path, docker_ready: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("M2_BASE_URL", "http://127.0.0.1:9")
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    assert client.get("/health").json()["member"] == "M3"

    resp = client.post(
        "/experiments",
        json={
            "scope_id": "score-v1",
            "source": "live",
            "mapping_ids": ["map-does-not-exist"],
            "repair_budget": 1,
            "timeout_s": 30,
            "warmup": 0,
            "repetitions": 1,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    run_id = body["run_id"]
    assert body["source"] == "synthetic", "dot-v1 is a fixture suite and must never be labeled live"

    detail = _wait(client, run_id)
    assert detail["status"] == "completed"
    assert detail["baseline_ok"] is True
    assert detail["mappings"][0]["mapping_id"] == "map-does-not-exist"
    assert detail["repair_attempts"]["rust"] >= 1 and detail["repair_attempts"]["go"] >= 1
    assert detail["versions"]["rust"].startswith("rustc 1.83")
    assert detail["timing_scope"]

    result = client.get(f"/experiments/{run_id}")
    assert result.status_code == 200
    payload = result.json()
    assert payload["schema_version"] == 1 and payload["source"] == "synthetic"
    assert payload["expected_tests"] == 4
    assert [r["target"] for r in payload["results"]] == ["python", "rust", "go"]
    for row in payload["results"]:
        assert row["build_ok"] is True and row["passed"] == 4 and row["total"] == 4
        assert len(row["runtime_ms"]) == 4
        assert row["peak_ram_mb"] is not None and row["cpu_pct"] is not None
        assert row["cpu_pct"] < 500

    events = [line for line in client.get(f"/experiments/{run_id}/events").text.splitlines() if line.startswith("data: ")]
    assert len(events) >= 10
    parsed = [__import__("json").loads(line[6:]) for line in events]
    assert all({"run_id", "target", "stage", "attempt", "status", "message"} <= set(e) for e in parsed)
    assert any(e["stage"] == "repair" for e in parsed)
    assert any(e["stage"] == "done" for e in parsed)

    exported = client.get(f"/experiments/{run_id}/export")
    assert exported.status_code == 200
    zip_path = tmp_path / "downloaded.zip"
    zip_path.write_bytes(exported.content)
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        assert "export.zip" not in names
        assert any("scores.py" in n for n in names) or any("main.go" in n for n in names)


def test_repair_budget_zero_excludes_failed_targets(tmp_path: Path, docker_ready: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("M2_BASE_URL", "http://127.0.0.1:9")
    client = TestClient(create_app(_settings(tmp_path)))
    run_id = client.post(
        "/experiments",
        json={"scope_id": "score-v1", "repair_budget": 0, "timeout_s": 30},
    ).json()["run_id"]
    _wait(client, run_id)
    results = {r["target"]: r for r in client.get(f"/experiments/{run_id}").json()["results"]}
    assert results["python"]["passed"] == 4
    for target in ("rust", "go"):
        assert results[target]["passed"] == 3 and results[target]["total"] == 4
        assert results[target]["runtime_ms"] == []
        assert results[target]["peak_ram_mb"] is None and results[target]["cpu_pct"] is None


def test_baseline_failure_marks_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("M2_BASE_URL", "http://127.0.0.1:9")

    def fake_execute(target, package, suite, **kwargs):
        if target == "python":
            return SuiteRun(True, "", 2, 4, ["unequal_lengths"])
        return SuiteRun(True, "", 4, 4)

    monkeypatch.setattr("app.handoff_engine.execute_suite", fake_execute)
    client = TestClient(create_app(_settings(tmp_path)))
    run_id = client.post("/experiments", json={"scope_id": "score-v1", "repair_budget": 0}).json()["run_id"]
    detail = _wait(client, run_id)
    assert detail["baseline_ok"] is False
    assert detail["status"] == "blocked_baseline_failed"
    assert "must block comparison" in client.get(f"/experiments/{run_id}/events").text
