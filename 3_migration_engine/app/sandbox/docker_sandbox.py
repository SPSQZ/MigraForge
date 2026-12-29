from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import Settings, get_settings

IMAGE_NAMES = {
    "python": "migration-engine-python:latest",
    "rust": "migration-engine-rust:latest",
    "go": "migration-engine-go:latest",
}


@dataclass
class CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""
    duration_s: float = 0.0
    timed_out: bool = False
    command: str = ""


@dataclass
class SandboxCall:
    command: str
    network: bool
    image: str
    timeout_s: float


class SandboxError(RuntimeError):
    pass


class MockSandbox:
    """Deterministic sandbox for frontend integration and tests; no Docker needed."""

    def __init__(self, responses: dict[str, CommandResult] | None = None) -> None:
        self.responses = responses or {}
        self.calls: list[SandboxCall] = []
        self.network_calls: list[SandboxCall] = []

    def run(
        self,
        workspace: Path,
        command: list[str] | str,
        language: str = "python",
        timeout_s: float = 60.0,
        network: bool = False,
        env: dict[str, str] | None = None,
    ) -> CommandResult:
        cmd_str = command if isinstance(command, str) else " ".join(shlex.quote(c) for c in command)
        call = SandboxCall(command=cmd_str, network=network, image=IMAGE_NAMES.get(language, ""), timeout_s=timeout_s)
        self.calls.append(call)
        if network:
            self.network_calls.append(call)
        for key, result in self.responses.items():
            if key in cmd_str:
                return result
        return CommandResult(returncode=0, stdout="[mock] ok\n", stderr="", duration_s=0.001, command=cmd_str)

    def build_image(self, language: str, dockerfile: Path) -> CommandResult:
        return CommandResult(returncode=0, stdout=f"[mock] image {IMAGE_NAMES.get(language)} built")


class DockerSandbox:
    """Per-command Docker container with strict resource limits and network policy.

    Only the per-experiment workspace is mounted. Host secrets, ~/.ssh and the
    original repository are never mounted. Docker is a hackathon-level mitigation,
    not a complete boundary for arbitrary untrusted code.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client: Any | None = None

    def _docker_client(self) -> Any:
        if self._client is None:
            import docker

            self._client = docker.from_env()
        return self._client

    def image_for(self, language: str) -> str:
        return IMAGE_NAMES.get(language, IMAGE_NAMES["python"])

    def _container_kwargs(
        self, workspace: Path, network: bool, env: dict[str, str] | None
    ) -> dict[str, Any]:
        clean_env = {
            "PATH": "/usr/local/cargo/bin:/usr/local/go/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": "/tmp",
            "LANG": "C.UTF-8",
            "RUSTUP_HOME": "/usr/local/rustup",
            "CARGO_HOME": "/usr/local/cargo",
            "CARGO_NET_OFFLINE": "true",
            "CARGO_INCREMENTAL": "0",
            "GOPATH": "/workspace/.go",
            "GOMODCACHE": "/go/pkg/mod",
            "GOCACHE": "/workspace/.gocache",
            "GOPROXY": "off",
            "GOTOOLCHAIN": "local",
            "GOSUMDB": "off",
        }
        if env:
            for k, v in env.items():
                if k.upper() not in {"PATH", "HOME", "LANG"} and not any(
                    tok in k.upper() for tok in ("KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL")
                ):
                    clean_env[k] = v
        return {
            "image": None,
            "command": None,
            "name": f"me-{uuid.uuid4().hex[:12]}",
            "detach": True,
            "stdout": True,
            "stderr": True,
            "working_dir": "/workspace",
            "user": f"{os.getuid()}:{os.getgid()}" if hasattr(os, "getuid") else "10001:10001",
            "read_only": False,
            "mem_limit": f"{self.settings.sandbox_memory_mb}m",
            "nano_cpus": int(self.settings.sandbox_cpus * 1_000_000_000),
            "pids_limit": self.settings.sandbox_pids_limit,
            "network_mode": "default" if (network and self.settings.network_install_phase) else "none",
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "volumes": {str(workspace.resolve()): {"bind": "/workspace", "mode": "rw"}},
            "environment": clean_env,
            "tmpfs": {"/tmp": "rw,noexec,nosuid,size=64m"},
            "auto_remove": False,
        }

    def _run_sdk(
        self,
        workspace: Path,
        command: list[str] | str,
        language: str,
        timeout_s: float,
        network: bool,
        env: dict[str, str] | None,
    ) -> CommandResult:
        client = self._docker_client()
        kwargs = self._container_kwargs(workspace, network, env)
        kwargs["image"] = self.image_for(language)
        kwargs["command"] = command
        container = client.containers.run(**kwargs)
        cmd_str = command if isinstance(command, str) else " ".join(shlex.quote(c) for c in command)
        started = time.monotonic()
        timed_out = False
        try:
            result = container.wait(timeout=timeout_s)
            rc = int(result.get("StatusCode", 1))
            stdout = container.logs(stdout=True, stderr=False).decode("utf-8", "replace")
            stderr = container.logs(stdout=False, stderr=True).decode("utf-8", "replace")
        except Exception:
            timed_out = True
            rc = 124
            stdout, stderr = "", "execution timed out"
            try:
                container.kill()
                container.wait(timeout=5)
            except Exception:
                pass
        finally:
            try:
                container.remove(force=True)
            except Exception:
                pass
        return CommandResult(
            returncode=rc,
            stdout=stdout,
            stderr=stderr,
            duration_s=round(time.monotonic() - started, 4),
            timed_out=timed_out,
            command=cmd_str,
        )

    def _run_cli(
        self,
        workspace: Path,
        command: list[str] | str,
        language: str,
        timeout_s: float,
        network: bool,
        env: dict[str, str] | None,
    ) -> CommandResult:
        name = f"me-{uuid.uuid4().hex[:12]}"
        kwargs = self._container_kwargs(workspace, network, env)
        args = [
            "docker", "run", "--rm", "--name", name,
            "--workdir", "/workspace", "--user", f"{os.getuid()}:{os.getgid()}" if hasattr(os, "getuid") else "10001:10001",
            "--memory", f"{self.settings.sandbox_memory_mb}m",
            "--cpus", str(self.settings.sandbox_cpus),
            "--pids-limit", str(self.settings.sandbox_pids_limit),
            "--network", kwargs["network_mode"],
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
            "-v", f"{workspace.resolve()}:/workspace",
        ]
        for k, v in kwargs["environment"].items():
            args.extend(["-e", f"{k}={v}"])
        args.append(self.image_for(language))
        if isinstance(command, str):
            args.extend(["/bin/sh", "-c", command])
        else:
            args.extend(command)
        cmd_str = " ".join(shlex.quote(a) for a in args)
        started = time.monotonic()
        try:
            proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout_s, check=False)
            return CommandResult(proc.returncode, proc.stdout, proc.stderr, round(time.monotonic() - started, 4), False, cmd_str)
        except subprocess.TimeoutExpired as exc:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
            return CommandResult(
                124, "", str(exc.stdout or "") + "\nexecution timed out",
                round(time.monotonic() - started, 4), True, cmd_str,
            )

    def run(
        self,
        workspace: Path,
        command: list[str] | str,
        language: str = "python",
        timeout_s: float = 60.0,
        network: bool = False,
        env: dict[str, str] | None = None,
    ) -> CommandResult:
        try:
            return self._run_sdk(workspace, command, language, timeout_s, network, env)
        except Exception:
            if not shutil.which("docker"):
                raise SandboxError("docker SDK and CLI unavailable")
            return self._run_cli(workspace, command, language, timeout_s, network, env)

    def build_image(self, language: str, dockerfile: Path) -> CommandResult:
        tag = self.image_for(language)
        try:
            client = self._docker_client()
            stream = client.images.build(path=str(dockerfile.parent), dockerfile=dockerfile.name, tag=tag, rm=True)
            logs = "".join(str(chunk.get("stream", "")) for chunk in stream[1])
            return CommandResult(0, logs)
        except Exception as exc:
            proc = subprocess.run(
                ["docker", "build", "-f", str(dockerfile), "-t", tag, str(dockerfile.parent)],
                capture_output=True, text=True, check=False,
            )
            return CommandResult(proc.returncode, proc.stdout, proc.stderr or str(exc))


class LocalSandbox:
    """Runs build commands directly in the isolated workspace on the host (dev/fallback).

    Not a security boundary: use DockerSandbox for untrusted code. Never mounts or
    exposes host secrets; sanitizes environment and enforces a timeout.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def run(
        self,
        workspace: Path,
        command: list[str] | str,
        language: str = "python",
        timeout_s: float = 60.0,
        network: bool = False,
        env: dict[str, str] | None = None,
    ) -> CommandResult:
        cmd_str = command if isinstance(command, str) else " ".join(shlex.quote(c) for c in command)
        clean = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", str(workspace)),
            "LANG": "C.UTF-8",
        }
        for key in ("RUSTUP_HOME", "CARGO_HOME", "GOROOT", "GOPATH", "GOCACHE", "GOMODCACHE", "GOTOOLCHAIN"):
            if key in os.environ:
                clean[key] = os.environ[key]
        if env:
            for k, v in env.items():
                if k.upper() not in {"PATH", "HOME", "LANG"} and not any(
                    tok in k.upper() for tok in ("KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL")
                ):
                    clean[k] = v
        started = time.monotonic()
        try:
            proc = subprocess.run(
                command if isinstance(command, str) else command,
                cwd=str(workspace.resolve()),
                env=clean,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                shell=isinstance(command, str),
                check=False,
            )
            return CommandResult(proc.returncode, proc.stdout, proc.stderr, round(time.monotonic() - started, 4), False, cmd_str)
        except subprocess.TimeoutExpired as exc:
            return CommandResult(124, "", str(exc.stderr or "") + "\nexecution timed out", round(time.monotonic() - started, 4), True, cmd_str)

    def build_image(self, language: str, dockerfile: Path) -> CommandResult:
        return CommandResult(0, "[local] no image build required")


def make_sandbox(settings: Settings | None = None) -> DockerSandbox | MockSandbox | LocalSandbox:
    cfg = settings or get_settings()
    backend = (cfg.sandbox_backend or "auto").strip().lower()
    if backend == "local":
        return LocalSandbox(cfg)
    if backend == "docker":
        return DockerSandbox(cfg)
    if backend == "mock" or cfg.mock_sandbox:
        return MockSandbox()
    return DockerSandbox(cfg)
