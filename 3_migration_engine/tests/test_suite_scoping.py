from __future__ import annotations

import shlex
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.handoff_main import create_app
from app.handoff_schemas import SuiteCase, SuiteDefinition
from app.suite_executor import (
    SuiteRun,
    _case_payload,
    _suite_script,
    execute_suite,
    load_suite,
    register_suite,
)
from test_handoff import _docker_images_present, _settings


def _custom_suite() -> SuiteDefinition:
    return SuiteDefinition(
        suite_id="sub-v1",
        workload_id="arithmetic-v1",
        scope_id="calc.py::sub",
        fn="sub",
        arg_order=["a", "b"],
        source="live",
        expected_tests=3,
        tolerance=1e-6,
        cases=[
            SuiteCase(case_id="basic", inputs={"a": 10, "b": 4}, expected=6.0),
            SuiteCase(case_id="negative", inputs={"a": 2, "b": 5}, expected=-3.0),
            SuiteCase(case_id="bad_type", inputs={"a": "x", "b": 1}, expected={"error": "bad_type"}),
        ],
    )


def test_dot_v1_payload_unchanged() -> None:
    suite = load_suite("dot-v1")
    script = _suite_script(suite, "python", 0, 1)
    assert 'payload=\'{"fn": "score", "args": [[1, 2], [3, 4]]}\'' in script
    assert _case_payload(suite, suite.cases[0]) == '{"fn": "score", "args": [[1, 2], [3, 4]]}'


def test_generic_fn_arg_order_and_shell_quoting() -> None:
    suite = _custom_suite()
    assert _case_payload(suite, suite.cases[0]) == '{"fn": "sub", "args": [10, 4]}'
    script = _suite_script(suite, "python", 0, 1)
    assert 'payload=\'{"fn": "sub", "args": [10, 4]}\'' in script
    quoted = SuiteDefinition(
        suite_id="quote-v1", workload_id="q", fn="run", expected_tests=1,
        cases=[SuiteCase(case_id="c1", inputs={"s": "it's"}, expected=0.0)],
    )
    script = _suite_script(quoted, "python", 0, 1)
    assert f"payload={shlex.quote(_case_payload(quoted, quoted.cases[0]))}" in script


def test_register_and_load_suite_with_traversal_guard(tmp_path: Path) -> None:
    suite = _custom_suite()
    path = register_suite(suite, tmp_path)
    assert path.is_file()
    assert load_suite("sub-v1", artifacts_dir=tmp_path) == suite
    assert load_suite("dot-v1", artifacts_dir=tmp_path).suite_id == "dot-v1"
    with pytest.raises(ValueError, match="unknown suite"):
        load_suite("../etc/passwd", artifacts_dir=tmp_path)


def test_runner_inline_and_registered_suite_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("M2_BASE_URL", "http://127.0.0.1:9")
    seen: list[SuiteDefinition] = []

    def fake_execute(target, package, suite, **kwargs):
        seen.append(suite)
        return SuiteRun(True, "", len(suite.cases), len(suite.cases))

    monkeypatch.setattr("app.suite_executor.execute_suite", fake_execute)
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    suite = _custom_suite()

    assert client.post("/runner/suites", json=suite.model_dump(mode="json")).status_code == 201
    assert client.post("/runner/suites", json=load_suite("dot-v1").model_dump(mode="json")).status_code == 409
    assert client.get("/runner/suites/sub-v1").json()["fn"] == "sub"
    assert client.get("/runner/suites/not-there").status_code == 404

    inline = client.post(
        "/runner/compatibility",
        json={"target": "python", "package": "numpy", "suite": suite.model_dump(mode="json")},
    )
    assert inline.status_code == 200
    assert inline.json() == {"suite_id": "sub-v1", "status": "passed", "passed": 3, "total": 3, "failed_cases": []}
    assert seen[-1].fn == "sub" and seen[-1].arg_order == ["a", "b"]

    by_id = client.post("/runner/compatibility", json={"target": "python", "package": "numpy", "suite_id": "sub-v1"})
    assert by_id.status_code == 200
    assert by_id.json()["suite_id"] == "sub-v1"
    assert seen[-1].scope_id == "calc.py::sub"


def _sub_driver() -> str:
    return '''import json
import sys

req = json.loads(sys.stdin.readline())
a, b = req["args"]
if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
    print(json.dumps({"error": "bad_type"}))
else:
    print(json.dumps({"result": a - b}))
'''


def test_generic_scope_verified_in_real_docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if not _docker_images_present():
        pytest.skip("migration-engine Docker images not built")
    monkeypatch.setenv("M2_BASE_URL", "http://127.0.0.1:9")
    settings: Settings = _settings(tmp_path)
    suite = _custom_suite()
    register_suite(suite, settings.artifacts_dir)

    def write_sub_candidate(workspace: Path, target, package, guard_lengths=False, suite=None):
        (workspace / "driver.py").write_text(_sub_driver(), encoding="utf-8")
        return [workspace / "driver.py"]

    outcome = execute_suite(
        "python",
        "numpy",
        suite,
        timeout_s=30,
        settings=settings,
        candidate_writer=write_sub_candidate,
    )
    assert outcome.build_ok is True
    assert outcome.passed == 3 and outcome.total == 3
    assert outcome.failed_cases == []
    assert outcome.peak_ram_mb is not None
