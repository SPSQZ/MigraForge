from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from migration_engine.build_manager import BuildManager
from migration_engine.config import Settings
from migration_engine.sandbox import CommandResult, MockSandbox, WorkspaceManager, tree_digest
from migration_engine.shared.schemas import GeneratedFile, FileRole


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 't.db'}",
        artifacts_dir=tmp_path / "artifacts",
        workspace_dir=tmp_path / "workspaces",
    )


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "orig"
    repo.mkdir()
    (repo / "calc.py").write_text("def fib(n):\n    return n if n < 2 else fib(n-1) + fib(n-2)\n")
    return repo


def test_workspace_isolation_and_original_unchanged(settings: Settings, sample_repo: Path):
    before = tree_digest(sample_repo)
    wm = WorkspaceManager(settings)
    ws_rust = wm.create("exp1", "rust", str(sample_repo))
    ws_go = wm.create("exp1", "go", str(sample_repo))
    assert ws_rust != ws_go
    assert ws_rust.is_dir() and (ws_rust / "calc.py").is_file()
    assert (ws_rust / ".git").is_dir()
    assert tree_digest(sample_repo) == before

    (ws_rust / "new.rs").write_text("fn main() {}\n")
    patch = wm.git_diff(ws_rust)
    assert "new.rs" in patch
    assert not (ws_go / "new.rs").exists()
    wm.cleanup("exp1")
    assert not ws_rust.exists()


def test_build_manager_writes_files_and_configs(settings: Settings, sample_repo: Path):
    wm = WorkspaceManager(settings)
    ws = wm.create("exp2", "rust", str(sample_repo))
    bm = BuildManager()
    files = [GeneratedFile(path="src/lib.rs", language="rust", content="pub fn fib(n: u64) -> u64 { n }\n")]
    cfgs = bm.dependency_configs("rust", {"serde": "1.0"}, files)
    assert cfgs[0].path == "Cargo.toml" and 'serde = { version = "1.0" }' in cfgs[0].content
    written = bm.write_generated_files(ws, files + cfgs)
    assert len(written) == 2
    assert (ws / "src/lib.rs").is_file() and (ws / "Cargo.toml").is_file()
    with pytest.raises(ValueError):
        bm.write_generated_files(ws, [GeneratedFile(path="../escape.rs", language="rust", content="x")])
    go_cfg = bm.dependency_configs("go", {}, [])
    assert go_cfg[0].path == "go.mod" and "go 1.22" in go_cfg[0].content


def test_mock_sandbox_network_policy_and_build(settings: Settings, sample_repo: Path):
    wm = WorkspaceManager(settings)
    ws = wm.create("exp3", "go", str(sample_repo))
    sb = MockSandbox(responses={"go build": CommandResult(0, "built ok")})
    bm = BuildManager()
    bm.write_generated_files(ws, bm.dependency_configs("go", {}, []))
    ok, log = bm.install(ws, "go", sb, allow_network=False)
    assert ok and "network disabled" in log
    assert sb.network_calls == []
    ok, _ = bm.install(ws, "go", sb, allow_network=True)
    assert ok and len(sb.network_calls) == 1 and sb.network_calls[0].network is True
    res = bm.build(ws, "go", sb)
    assert res.success is True and "built ok" in res.log
    assert all(c.network is False for c in sb.calls if c != sb.network_calls[0])


@pytest.mark.skipif(shutil.which("cargo") is None, reason="cargo toolchain unavailable")
def test_real_rust_build(tmp_path: Path):
    ws = tmp_path / "rustproj"
    bm = BuildManager()
    files = [
        GeneratedFile(path="Cargo.toml", language="rust", role=FileRole.CONFIG,
                      content='[package]\nname = "fibtest"\nversion = "0.1.0"\nedition = "2021"\n'),
        GeneratedFile(path="src/lib.rs", language="rust", role=FileRole.MIGRATED,
                      content="pub fn fib(n: u64) -> u64 { if n < 2 { n } else { fib(n-1) + fib(n-2) } }\n"),
    ]
    bm.write_generated_files(ws, files)
    class LocalSandbox(MockSandbox):
        def run(self, workspace, command, language="python", timeout_s=60.0, network=False, env=None):
            self.calls.append(command)
            p = subprocess.run(command, cwd=str(workspace), capture_output=True, text=True, timeout=timeout_s)
            return CommandResult(p.returncode, p.stdout, p.stderr)
    res = bm.build(ws, "rust", LocalSandbox())
    assert res.success, res.log


@pytest.mark.skipif(shutil.which("go") is None, reason="go toolchain unavailable")
def test_real_go_build(tmp_path: Path):
    ws = tmp_path / "goproj"
    bm = BuildManager()
    files = [
        GeneratedFile(path="go.mod", language="go", role=FileRole.CONFIG, content="module fibtest\n\ngo 1.22\n"),
        GeneratedFile(path="main.go", language="go", role=FileRole.MIGRATED,
                      content='package main\nfunc fib(n int) int { if n < 2 { return n }; return fib(n-1) + fib(n-2) }\nfunc main() { _ = fib(5) }\n'),
    ]
    bm.write_generated_files(ws, files)
    class LocalSandbox(MockSandbox):
        def run(self, workspace, command, language="python", timeout_s=60.0, network=False, env=None):
            self.calls.append(command)
            p = subprocess.run(command, cwd=str(workspace), capture_output=True, text=True, timeout=timeout_s)
            return CommandResult(p.returncode, p.stdout, p.stderr)
    res = bm.build(ws, "go", LocalSandbox())
    assert res.success, res.log
