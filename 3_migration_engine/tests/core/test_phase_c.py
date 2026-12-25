from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import pytest

from migration_engine.code_migrator import CodeMigrator, GeneratedCodeBundle, MigrationError
from migration_engine.config import Settings
from migration_engine.context_builder import ContextBuilder
from migration_engine.llm.client import LLMClient, LLMConfigError, MockLLMClient, env_llm_config
from migration_engine.shared.schemas import (
    ExperimentConfig,
    FileRole,
    GeneratedFile,
    InterfaceContract,
    ScopeItem,
    ScopeKind,
    TargetSpec,
)

SAMPLE_PY = """import math
import numpy as np

def fib(n):
    if n <= 1:
        return n
    return fib(n - 1) + fib(n - 2)

def area(r):
    return 3.14 * r * r
"""


def _config(root: Path) -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id="phase-c-test",
        repository_ref=str(root),
        scope=[ScopeItem(path="calc.py", kind=ScopeKind.FILE)],
        interface_contracts=[InterfaceContract(name="fib", signature="fib(n: int) -> int")],
        targets=[TargetSpec(language="rust"), TargetSpec(language="go")],
        dependency_mapping={"rust": {"numpy": "ndarray", "math": "std::f64"}, "go": {"numpy": "gonum"}},
    )


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "calc.py").write_text(SAMPLE_PY, encoding="utf-8")
    return tmp_path


def test_context_builder_reads_scope_and_maps_dependencies(workspace: Path) -> None:
    cfg = _config(workspace)
    ctx = ContextBuilder().build(cfg, cfg.targets[0], workspace=workspace)
    assert len(ctx.source_files) == 1
    assert ctx.source_files[0].path == "calc.py"
    assert "numpy" in ctx.external_dependencies
    assert "math" not in ctx.external_dependencies
    assert ctx.external_dependencies["numpy"] == "ndarray"
    assert ctx.dependency_mapping["numpy"] == "ndarray"
    assert "fib" in ctx.rendered
    assert "TARGET: rust" in ctx.rendered


def test_llm_client_mock_mode_with_responder() -> None:
    def responder(prompt: str, output_type: type):
        assert "Migrate" in prompt
        return output_type(files=[GeneratedFile(path="src/main.rs", language="rust", content="fn main() {}")])

    client = MockLLMClient(responder)
    result = client.generate_structured("Migrate this", GeneratedCodeBundle)
    assert result.files[0].path == "src/main.rs"
    assert len(client.calls) == 1


def test_llm_client_requires_provider_in_real_mode() -> None:
    client = LLMClient(settings=Settings(mock_llm=False), llm_config=None)
    with pytest.raises(LLMConfigError, match="LLM_PROVIDER"):
        client._resolve_agent(GeneratedCodeBundle)


def test_env_llm_config_reads_settings() -> None:
    cfg = env_llm_config(Settings(llm_provider="openai", llm_model="gpt-4o"))
    assert cfg.provider == "openai"
    assert cfg.model == "gpt-4o"


@pytest.mark.parametrize("language", ["rust", "go"])
def test_deterministic_migration_generates_compilable_code(workspace: Path, language: str, tmp_path: Path) -> None:
    cfg = _config(workspace)
    target = TargetSpec(language=language)
    ctx = ContextBuilder().build(cfg, target, workspace=workspace)
    files = CodeMigrator().generate(ctx, deterministic=True)
    paths = {f.path: f.content for f in files}
    assert files[0].role == FileRole.CONFIG
    assert any(f.role == FileRole.MIGRATED and f.language == language for f in files)

    build_dir = tmp_path / f"build_{language}"
    build_dir.mkdir()
    for rel, content in paths.items():
        out = build_dir / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")

    if language == "rust":
        proc = subprocess.run(["cargo", "build", "--offline"], cwd=build_dir, capture_output=True, text=True)
    else:
        proc = subprocess.run(["go", "build", "-o", "migrated", "."], cwd=build_dir, capture_output=True, text=True)
    assert proc.returncode == 0, f"{language} build failed:\n{proc.stdout}\n{proc.stderr}"


def test_deterministic_migration_rejects_unsafe_llm_paths(workspace: Path) -> None:
    cfg = _config(workspace)
    ctx = ContextBuilder().build(cfg, cfg.targets[0], workspace=workspace)

    def bad_responder(prompt: str, output_type: type):
        return output_type(files=[GeneratedFile(path="../escape.rs", language="rust", content="")])

    client = MockLLMClient(bad_responder)
    with pytest.raises(MigrationError, match="unsafe generated path"):
        CodeMigrator(llm_client=client).generate(ctx, deterministic=False)
