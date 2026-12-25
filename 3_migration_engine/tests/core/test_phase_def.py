from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from migration_engine.benchmarking import BenchmarkRunner, build_payloads
from migration_engine.code_migrator import CodeMigrator
from migration_engine.context_builder import ContextBuilder
from migration_engine.interoperability import InteropError, generate_interop, resolve_strategy
from migration_engine.shared.schemas import (
    ExperimentConfig,
    FinalValidationStatus,
    InterfaceContract,
    ScopeItem,
    ScopeKind,
    TargetSpec,
    TestCaseSpec,
)
from migration_engine.validation import FunctionalTester, check_equivalence, compare_values, generate_tests

CALC_PY = """def fib(n):
    if n <= 1:
        return n
    return fib(n - 1) + fib(n - 2)

def square(x):
    return x * x
"""


def _setup(tmp_path: Path, language: str):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calc.py").write_text(CALC_PY, encoding="utf-8")
    cfg = ExperimentConfig(
        experiment_id="phase-def",
        repository_ref=str(root),
        scope=[ScopeItem(path="calc.py", kind=ScopeKind.FILE)],
        interface_contracts=[
            InterfaceContract(
                name="fib", signature="fib(n: int) -> int",
                inputs=[{"name": "n", "data_type": "int"}],
                outputs=[{"name": "result", "data_type": "int"}],
            ),
            InterfaceContract(
                name="square", signature="square(x: int) -> int",
                inputs=[{"name": "x", "data_type": "int"}],
                outputs=[{"name": "result", "data_type": "int"}],
            ),
        ],
        targets=[TargetSpec(language=language)],
    )
    target = cfg.targets[0]
    ctx = ContextBuilder().build(cfg, target, workspace=root)
    files = CodeMigrator().generate(ctx, deterministic=True)
    build_dir = tmp_path / f"build_{language}"
    build_dir.mkdir()
    for f in files:
        out = build_dir / f.path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(f.content, encoding="utf-8")
    if language == "rust":
        assert subprocess.run(["cargo", "build", "--release", "--offline"], cwd=build_dir, capture_output=True).returncode == 0
        binary = build_dir / "target" / "release" / "migrated_component"
    else:
        assert subprocess.run(["go", "build", "-o", "migrated", "."], cwd=build_dir, capture_output=True).returncode == 0
        binary = build_dir / "migrated"
    return cfg, ctx, files, build_dir, binary, root / "calc.py"


def test_comparator_numeric_dict_list_and_float_tolerance() -> None:
    assert compare_values(5, 5)[0]
    assert compare_values(5, 6)[0] is False
    assert compare_values({"a": [1, 2.0000001]}, {"a": [1, 2.0]}, tolerance=1e-6)[0]
    assert check_equivalence("t1", 1.0, 1.05, tolerance=0.1).match
    assert not check_equivalence("t1b", 1.0, 1.5, tolerance=0.1).match
    assert not check_equivalence("t2", True, 1).match
    assert not check_equivalence("t3", [1], [1, 2]).match


def test_generate_tests_existing_and_deterministic() -> None:
    cfg = ExperimentConfig(
        experiment_id="t", repository_ref=".",
        interface_contracts=[InterfaceContract(name="f", signature="f(n)", inputs=[{"name": "n", "data_type": "int"}])],
        tests=[TestCaseSpec(id="existing-1", name="f(3)", inputs={"n": 3}, expected_output=6, source="existing", entrypoint="f")],
    )
    tests = generate_tests(cfg)
    assert tests[0].source == "existing" and tests[0].id == "existing-1"
    assert any(t.source == "generated" and t.entrypoint == "f" for t in tests)


def test_interop_strategy_resolution() -> None:
    assert resolve_strategy("auto", offline=True) == "subprocess"
    assert resolve_strategy("binding", offline=True) == "binding"
    with pytest.raises(InteropError):
        resolve_strategy("grpc")


@pytest.mark.parametrize("language", ["rust", "go"])
def test_interop_bridge_and_functional_validation_and_benchmark(tmp_path: Path, language: str) -> None:
    cfg, ctx, files, build_dir, binary, baseline = _setup(tmp_path, language)
    plan = generate_interop(ctx, files)
    assert plan.strategy == "subprocess"
    bridge = next(f for f in plan.files if f.path == "interop_bridge.py")
    assert "def fib(" in bridge.content and "MigratedComponent" in bridge.content

    tests = generate_tests(cfg)
    tester = FunctionalTester(timeout_s=20.0)
    result = tester.run(tests, binary, target=language, baseline_module=baseline)
    assert result.tests_total == len(tests)
    assert result.final_status == FinalValidationStatus.PASSED, result.failed_tests

    bridge_file = build_dir / "interop_bridge.py"
    bridge_file.write_text(bridge.content, encoding="utf-8")
    import importlib.util

    spec = importlib.util.spec_from_file_location("interop_bridge", bridge_file)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    comp = mod.MigratedComponent(binary=binary)
    assert comp.fib(10) == 55
    assert comp.square(7) == 49

    real = BenchmarkRunner(synthetic=False).benchmark(language, binary, tests, iterations=2, warmup_iterations=1)
    assert not real.synthetic
    assert real.execution_time_ms > 0
    assert len(build_payloads(tests)) == len(tests)

    synth = BenchmarkRunner(synthetic=True).benchmark(language)
    assert synth.synthetic and "SYNTHETIC" in (synth.notes or "")
