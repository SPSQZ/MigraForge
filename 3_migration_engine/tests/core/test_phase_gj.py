from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from migration_engine.config import Settings
from migration_engine.context_builder import ContextBuilder
from migration_engine.database import ExperimentStore
from migration_engine.error_repair import RepairLoop
from migration_engine.exporter import Exporter
from migration_engine.main import create_app
from migration_engine.sandbox import tree_digest
from migration_engine.shared.schemas import (
    ExperimentConfig,
    ExperimentConstraints,
    ExperimentStatus,
    FinalValidationStatus,
    GeneratedFile,
    InterfaceContract,
    LLMConfig,
    ScopeItem,
    TargetSpec,
    TestCaseSpec,
)

SAMPLE_APP = ROOT / "sample_python_app"


def real_config(experiment_id: str = "exp-e2e") -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id=experiment_id,
        repository_ref=str(SAMPLE_APP),
        scope=[ScopeItem(path="calc.py", kind="file")],
        interface_contracts=[
            InterfaceContract(name="fib", signature="fib(n: int) -> int", inputs=["n"], outputs=["int"])
        ],
        targets=[TargetSpec(language="rust"), TargetSpec(language="go")],
        dependency_mapping={"rust": {}, "go": {}},
        tests=[TestCaseSpec(id="t1", inputs={"n": 5}, expected_output=5, source="existing")],
        constraints=ExperimentConstraints(repair_budget=2, benchmark_iterations=4, benchmark_warmup_iterations=1),
        llm_config=LLMConfig(),
    )


@pytest.fixture
def local_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'e2e.db'}",
        artifacts_dir=tmp_path / "artifacts",
        workspace_dir=tmp_path / "workspaces",
        mock_llm=True,
        mock_sandbox=False,
        sandbox_backend="local",
    )


def test_repair_loop_mock_skip_and_success():
    cfg = real_config("exp-repair")
    ctx = ContextBuilder().build(cfg, TargetSpec(language="rust"), workspace=SAMPLE_APP)
    files = [GeneratedFile(path="src/main.rs", language="rust", content="fn main() {}")]
    outcome = RepairLoop(llm_client=None, budget=3).run(ctx, files, lambda f: (False, "broken"))
    assert outcome.repaired is False and outcome.exhausted is False
    assert "MOCK_LLM=true" in outcome.final_log

    class FakeLLM:
        mock = False

        def generate_structured(self, prompt, output_type):
            return output_type(files=[GeneratedFile(path="src/main.rs", language="rust", content="fn main() { println!(\"fixed\"); }")])

    called = {"n": 0}

    def check(f):
        called["n"] += 1
        return (called["n"] >= 2, "ok" if called["n"] >= 2 else "compile error")

    outcome = RepairLoop(llm_client=FakeLLM(), budget=3).run(ctx, files, check)
    assert outcome.repaired is True and outcome.attempts == 1


def test_exporter_writes_artifacts(tmp_path: Path):
    exp = Exporter(tmp_path / "artifacts")
    files = [GeneratedFile(path="src/main.rs", language="rust", content="fn main() {}")]
    artifacts, patch = exp.export("exp-i", "rust", files, "diff --git a/x b/x\n", "build ok", None, None, [])
    names = {a.name for a in artifacts}
    assert {"generated/src/main.rs", "changes.patch", "build.log", "validation.json", "benchmarks.json", "tests.json"} <= names
    assert any(a.kind.value == "patch" for a in artifacts)
    assert "diff --git" in patch


def test_full_local_e2e_rust_and_go_api(local_settings: Settings):
    original_digest = tree_digest(SAMPLE_APP)
    app = create_app(local_settings)
    config = real_config("exp-e2e")
    with TestClient(app) as client:
        r = client.post("/experiments", json=config.model_dump(mode="json"))
        assert r.status_code == 200
        assert r.json()["targets"] == ["rust", "go"]

        r = client.post("/experiments/exp-e2e/start")
        assert r.status_code == 200 and r.json()["status"] == "accepted"

        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            status = client.get("/experiments/exp-e2e/status").json()
            if status["overall_status"] in {"completed", "failed"}:
                break
            time.sleep(0.1)

        assert status["overall_status"] == ExperimentStatus.COMPLETED.value
        data = client.get("/experiments/exp-e2e").json()
        for res in data["results"]:
            assert res["validation"]["final_status"] == FinalValidationStatus.PASSED.value, res["errors"] + [res["validation"]["build_log"][-500:]]
            assert res["validation"]["tests_passed"] == res["validation"]["tests_total"] > 0
            assert res["benchmarks"]["synthetic"] is False
            assert res["benchmarks"]["execution_time_ms"] > 0
            assert res["build"]["success"] is True
            assert res["git_patch"] and "diff --git" in res["git_patch"]
            assert len(res["artifacts"]) >= 6
        assert {res["target"] for res in data["results"]} == {"rust", "go"}

        stream = client.get("/experiments/exp-e2e/stream")
        assert stream.status_code == 200 and "text/event-stream" in stream.headers["content-type"]
        events = [line[6:] for line in stream.text.splitlines() if line.startswith("data: ")]
        assert len(events) >= 4
        patch_resp = client.get("/experiments/exp-e2e/patch")
        assert patch_resp.status_code == 200 and "diff --git" in patch_resp.text
        artifacts = client.get("/experiments/exp-e2e/artifacts").json()
        assert artifacts and all(Path(a["path"]).is_file() for a in artifacts)

    assert tree_digest(SAMPLE_APP) == original_digest


def test_docker_sandbox_e2e_if_images(tmp_path: Path):
    try:
        import docker

        client = docker.from_env()
        client.ping()
        from migration_engine.sandbox.docker_sandbox import IMAGE_NAMES

        for image in IMAGE_NAMES.values():
            client.images.get(image)
    except Exception as exc:
        pytest.skip(f"docker images unavailable: {exc}")

    from migration_engine.main import create_app

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'docker_e2e.db'}",
        artifacts_dir=tmp_path / "artifacts",
        workspace_dir=tmp_path / "workspaces",
        mock_llm=True,
        mock_sandbox=False,
        sandbox_backend="docker",
    )
    original_digest = tree_digest(SAMPLE_APP)
    config = real_config("exp-docker")
    app = create_app(settings)
    with TestClient(app) as c:
        assert c.post("/experiments", json=config.model_dump(mode="json")).status_code == 200
        assert c.post("/experiments/exp-docker/start").status_code == 200
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            status = c.get("/experiments/exp-docker/status").json()
            if status["overall_status"] in {"completed", "failed"}:
                break
            time.sleep(0.2)
        data = c.get("/experiments/exp-docker").json()
        for res in data["results"]:
            assert res["validation"]["final_status"] == FinalValidationStatus.PASSED.value, (
                res["errors"] + [res["validation"]["build_log"][-800:]]
            )
            assert res["benchmarks"]["synthetic"] is False
    assert tree_digest(SAMPLE_APP) == original_digest
