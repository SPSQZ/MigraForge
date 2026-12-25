from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from migration_engine.config import Settings
from migration_engine.database import ExperimentStore
from migration_engine.main import create_app
from migration_engine.shared.schemas import (
    ExperimentConfig,
    ExperimentConstraints,
    ExperimentResult,
    ExperimentStatus,
    InterfaceContract,
    LLMConfig,
    ScopeItem,
    TargetSpec,
    TestCaseSpec,
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        artifacts_dir=tmp_path / "artifacts",
        workspace_dir=tmp_path / "workspaces",
    )


@pytest.fixture
def client(settings: Settings):
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


def sample_config(experiment_id: str = "exp-a") -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id=experiment_id,
        repository_ref=str(Path(__file__).resolve().parents[1] / "sample_python_app"),
        scope=[ScopeItem(path="calc.py", kind="file")],
        interface_contracts=[
            InterfaceContract(name="fib", signature="fib(n: int) -> int", inputs=["n"], outputs=["int"])
        ],
        targets=[
            TargetSpec(language="rust"),
            TargetSpec(language="go"),
        ],
        dependency_mapping={"rust": {}, "go": {}},
        tests=[TestCaseSpec(id="t1", inputs={"n": 5}, expected_output=5, source="existing")],
        constraints=ExperimentConstraints(repair_budget=3),
        llm_config=LLMConfig(),
    )


def test_schemas_roundtrip_and_defaults():
    cfg = sample_config()
    dumped = cfg.model_dump(mode="json")
    restored = ExperimentConfig.model_validate(dumped)
    assert restored == cfg
    assert cfg.targets[0].build_system.value == "cargo"
    assert cfg.targets[1].build_system.value == "go modules"
    assert cfg.interface_contracts[0].inputs[0].name == "n"
    assert cfg.constraints.repair_budget == 3


def test_store_persistence_and_events(tmp_path: Path):
    store = ExperimentStore(tmp_path / "store.db")
    cfg = sample_config("exp-store")
    store.create_experiment(cfg)
    assert store.get_config("exp-store") == cfg
    assert store.get_status_map("exp-store") == {
        "rust": ExperimentStatus.QUEUED,
        "go": ExperimentStatus.QUEUED,
    }
    result = ExperimentResult(experiment_id="exp-store", target="rust", status=ExperimentStatus.COMPLETED, progress=1.0)
    store.save_result(result)
    assert store.get_result("exp-store", "rust").status == ExperimentStatus.COMPLETED
    store.emit_event(
        __import__("migration_engine.shared.schemas", fromlist=["SSEEvent"]).SSEEvent(
            experiment_id="exp-store", target="rust", phase="completed",
            status=ExperimentStatus.COMPLETED, progress=1.0, message="done", timestamp="now",
        )
    )
    events = store.get_events("exp-store")
    assert len(events) == 1 and events[0].message == "done"
    assert store.request_cancel("exp-store") is True
    assert store.is_cancel_requested("exp-store") is True
    store.close()


def test_health_endpoint(client: TestClient):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_mock_experiment_flow(client: TestClient):
    cfg = sample_config("exp-mock")
    r = client.post("/experiments", json=cfg.model_dump(mode="json"))
    assert r.status_code == 200
    assert r.json()["targets"] == ["rust", "go"]

    r = client.post("/experiments/exp-mock/start")
    assert r.status_code == 200
    assert r.json()["status"] == "accepted"

    import time

    for _ in range(100):
        if client.get("/experiments/exp-mock/status").json()["overall_status"] in {"completed", "failed"}:
            break
        time.sleep(0.05)

    r = client.get("/experiments/exp-mock")
    assert r.status_code == 200
    data = r.json()
    assert data["overall_status"] == "completed", [x.get("errors") for x in data["results"]]
    assert {res["target"] for res in data["results"]} == {"rust", "go"}
    for res in data["results"]:
        assert res["validation"]["final_status"] == "passed"
        assert res["benchmarks"]["synthetic"] is True

    status = client.get("/experiments/exp-mock/status").json()
    assert status["overall_status"] == "completed"
    assert status["progress"] == 1.0

    assert client.get("/experiments/exp-mock/targets/rust/validation").json()["build_success"] is True
    assert client.get("/experiments/exp-mock/targets/go/benchmarks").json()["synthetic"] is True
    assert len(client.get("/experiments/exp-mock/targets/rust/logs").json()) >= 1
    assert isinstance(client.get("/experiments/exp-mock/artifacts").json(), list)
    assert client.get("/experiments/exp-mock/patch").status_code == 200
    assert client.get("/experiments/nonexistent").status_code == 404
