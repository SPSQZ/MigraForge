from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from .shared.schemas import BuildResult, GeneratedFile, FileRole
from .sandbox.docker_sandbox import DockerSandbox, MockSandbox

SAFE_CRATE = re.compile(r"^[A-Za-z0-9_-]+$")
SAFE_GO_MODULE = re.compile(r"^[A-Za-z0-9._/\-]+$")


class BuildManager:
    """Language-specific dependency installation and build/compile pipelines."""

    def write_generated_files(self, workspace: Path, files: list[GeneratedFile]) -> list[Path]:
        root = workspace.resolve()
        written: list[Path] = []
        for f in files:
            rel = Path(f.path)
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"unsafe generated file path: {f.path}")
            dest = (root / rel).resolve()
            if not str(dest).startswith(str(root)):
                raise ValueError(f"generated file escapes workspace: {f.path}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(f.content, encoding="utf-8")
            written.append(dest)
        return written

    def dependency_configs(
        self,
        language: str,
        dependency_mapping: dict[str, str],
        files: list[GeneratedFile],
        crate_name: str = "migrated_component",
    ) -> list[GeneratedFile]:
        existing = {Path(f.path).name for f in files}
        out: list[GeneratedFile] = []
        if language == "rust" and "Cargo.toml" not in existing:
            name = crate_name if SAFE_CRATE.match(crate_name) else "migrated_component"
            lines = [
                f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2021"\n',
                "[dependencies]",
            ]
            for src, replacement in sorted(dependency_mapping.items()):
                key = re.sub(r"[^A-Za-z0-9_-]", "_", src) or "dep"
                spec = replacement if any(ch in replacement for ch in "={/") else f'{{ version = "{replacement or "*"}" }}'
                lines.append(f'{key} = {spec}')
            out.append(GeneratedFile(path="Cargo.toml", language="rust", content="\n".join(lines) + "\n", role=FileRole.CONFIG))
        elif language == "go" and "go.mod" not in existing:
            lines = ["module migrated_component", "", "go 1.22", "", "require ("]
            for src, replacement in sorted(dependency_mapping.items()):
                mod = replacement if SAFE_GO_MODULE.match(replacement) else "github.com/example/placeholder"
                lines.append(f"\t{mod} v0.0.0")
            lines.append(")")
            out.append(GeneratedFile(path="go.mod", language="go", content="\n".join(lines) + "\n", role=FileRole.CONFIG))
        return out

    def install(
        self,
        workspace: Path,
        language: str,
        sandbox: DockerSandbox | MockSandbox,
        timeout_s: float = 300.0,
        allow_network: bool = True,
    ) -> tuple[bool, str]:
        if not allow_network:
            return True, "network disabled for install phase; skipped"
        if language == "rust" and (workspace / "Cargo.toml").is_file():
            res = sandbox.run(workspace, ["cargo", "fetch"], language=language, timeout_s=timeout_s, network=True)
        elif language == "go" and (workspace / "go.mod").is_file():
            res = sandbox.run(workspace, ["go", "mod", "download"], language=language, timeout_s=timeout_s, network=True)
        elif language == "python" and (workspace / "requirements.txt").is_file():
            res = sandbox.run(workspace, ["pip", "install", "-r", "requirements.txt"], language=language, timeout_s=timeout_s, network=True)
        else:
            return True, "no dependency manifest to install"
        log = (res.stdout or "") + (res.stderr or "")
        return res.returncode == 0 and not res.timed_out, log

    def build(
        self,
        workspace: Path,
        language: str,
        sandbox: DockerSandbox | MockSandbox,
        timeout_s: float = 300.0,
    ) -> BuildResult:
        commands = {
            "rust": ["cargo", "build", "--release"],
            "go": ["go", "build", "-buildvcs=false", "-o", "bin/migrated", "./..."],
            "python": ["python3", "-m", "compileall", "-q", "."],
        }
        command = commands.get(language)
        if command is None:
            return BuildResult(success=False, log=f"unsupported build language: {language}", command="")
        started = time.monotonic()
        res = sandbox.run(workspace, command, language=language, timeout_s=timeout_s, network=False)
        log = (res.stdout or "") + (("\n" + res.stderr) if res.stderr else "")
        return BuildResult(
            success=res.returncode == 0 and not res.timed_out,
            log=log,
            duration_s=round(time.monotonic() - started, 4),
            return_code=res.returncode,
            command=res.command,
        )
