from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
from pathlib import Path

from ..config import Settings, get_settings


class WorkspaceError(RuntimeError):
    pass


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )


def tree_digest(root: Path) -> dict[str, str]:
    """Content digest of every file under root; used to assert the original is untouched."""
    digest: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or ".git" in p.parts or "__pycache__" in p.parts:
            continue
        digest[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return digest


def _rmtree_force(path: Path) -> None:
    def _onexc(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    if path.exists():
        shutil.rmtree(path, onexc=_onexc)


class WorkspaceManager:
    """Creates and cleans isolated per-experiment/per-target workspace copies."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.base_dir = self.settings.workspace_dir.resolve()

    def _safe_id(self, value: str) -> str:
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in value)
        if not safe:
            raise WorkspaceError("empty workspace identifier")
        return safe

    def prepare_source(self, repository_ref: str) -> Path:
        ref = Path(repository_ref)
        if ref.is_dir():
            return ref.resolve()
        if repository_ref.startswith(("http://", "https://", "git@")):
            raise WorkspaceError(
                "remote GitHub clones require network; pass an already-local checkout "
                "or enable remote import via Member 1"
            )
        raise WorkspaceError(f"repository_ref not found: {repository_ref}")

    def create(self, experiment_id: str, target: str, repository_ref: str) -> Path:
        dest = self.base_dir / self._safe_id(experiment_id) / self._safe_id(target)
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        src = self.prepare_source(repository_ref)
        shutil.copytree(
            src,
            dest,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".pytest_cache", "node_modules", "venv", ".venv"),
        )
        if os.name != "nt":
            subprocess.run(["chmod", "-R", "a+rwX", str(dest)], check=False, capture_output=True)
        _run_git(["init", "-q"], dest)
        _run_git(["config", "user.email", "migration-engine@local"], dest)
        _run_git(["config", "user.name", "Migration Engine"], dest)
        _run_git(["add", "-A"], dest)
        _run_git(["commit", "-q", "-m", "baseline: original source"], dest)
        return dest

    def git_diff(self, workspace: Path) -> str:
        proc = _run_git(["add", "-A"], workspace)
        if proc.returncode != 0:
            return ""
        proc = _run_git(["diff", "--cached", "--binary", "--no-color"], workspace)
        return proc.stdout or ""

    def cleanup(self, experiment_id: str) -> None:
        path = self.base_dir / self._safe_id(experiment_id)
        _rmtree_force(path)

    def cleanup_target(self, experiment_id: str, target: str) -> None:
        path = self.base_dir / self._safe_id(experiment_id) / self._safe_id(target)
        _rmtree_force(path)
