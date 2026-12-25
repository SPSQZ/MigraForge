from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .context_builder import MigrationContext
from .shared.schemas import FileRole, GeneratedFile, InteropStrategy


class InteropError(RuntimeError):
    pass


@dataclass
class InteropPlan:
    strategy: str
    files: list[GeneratedFile]
    notes: str = ""


def _function_names(context: MigrationContext, target_files: list[GeneratedFile]) -> list[str]:
    names = [c.name for c in context.interface_contracts if c.name]
    if names:
        return names
    for f in target_files:
        if f.role == FileRole.MIGRATED:
            import re

            pattern = r"\bpub fn ([A-Za-z_][A-Za-z0-9_]*)\s*\(" if context.target == "rust" else r"\bfunc ([A-Za-z_][A-Za-z0-9_]*)\s*\("
            found = re.findall(pattern, f.content)
            if found:
                return [n for n in found if n != "main"]
    return []


def resolve_strategy(requested: str, offline: bool = True) -> str:
    if requested in {"rest", "grpc"}:
        raise InteropError(f"interop strategy '{requested}' is outside Member 3 MVP; use binding or subprocess")
    if requested == InteropStrategy.AUTO.value:
        if not offline:
            return "binding"
        return "subprocess"
    if requested in {"binding", "subprocess"}:
        return requested
    raise InteropError(f"unknown interop strategy: {requested}")


def _subprocess_bridge(context: MigrationContext, names: list[str]) -> str:
    binary_hint = "target/release/migrated_component" if context.target == "rust" else "bin/migrated"
    methods = "\n".join(
        f"""    def {name}(self, *args):
        return self.call({json.dumps(name)}, *args)
"""
        for name in names
    )
    return f'''"""Generated Python interop bridge calling the migrated {context.target} binary."""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

DEFAULT_BINARY = os.getenv(
    "MIGRATED_BINARY",
    str(Path(__file__).resolve().parent / "{binary_hint}"),
)


class MigratedComponent:
    def __init__(self, binary: str | os.PathLike[str] | None = None) -> None:
        self.binary = str(binary or DEFAULT_BINARY)

    def call(self, fn: str, *args: Any) -> Any:
        payload = json.dumps({{"fn": fn, "args": list(args)}}) + "\\n"
        proc = subprocess.run(
            [self.binary],
            input=payload,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        line = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
        if not line:
            raise RuntimeError("migrated binary returned no output")
        data = json.loads(line)
        if "error" in data:
            raise RuntimeError(str(data["error"]))
        return data.get("result")

{methods or "    pass\n"}'''


def _binding_bridge(context: MigrationContext, names: list[str]) -> str:
    lib_name = "libmigrated_component.so" if context.target == "rust" else "libmigrated.so"
    methods = "\n".join(
        f"""    def {name}(self, *args):
        return self.call({json.dumps(name)}, *args)
"""
        for name in names
    )
    return f'''"""Generated ctypes interop bridge for the migrated {context.target} shared library."""

import ctypes
import json
import os
from pathlib import Path
from typing import Any

DEFAULT_LIB = os.getenv(
    "MIGRATED_LIB",
    str(Path(__file__).resolve().parent / "{lib_name}"),
)


class MigratedComponent:
    def __init__(self, lib_path: str | os.PathLike[str] | None = None) -> None:
        self.lib = ctypes.CDLL(str(lib_path or DEFAULT_LIB))
        self.lib.run_json.argtypes = [ctypes.c_char_p]
        self.lib.run_json.restype = ctypes.c_char_p

    def call(self, fn: str, *args: Any) -> Any:
        payload = json.dumps({{"fn": fn, "args": list(args)}}).encode()
        raw = self.lib.run_json(payload)
        data = json.loads(raw.decode())
        if "error" in data:
            raise RuntimeError(str(data["error"]))
        return data.get("result")

{methods or "    pass\n"}'''


def generate_interop(
    context: MigrationContext,
    target_files: list[GeneratedFile],
    requested_strategy: str | None = None,
    offline: bool = True,
) -> InteropPlan:
    strategy = resolve_strategy(requested_strategy or context.target_info.split("interop_strategy=")[-1].strip(), offline)
    names = _function_names(context, target_files)
    files: list[GeneratedFile] = []
    if strategy == "subprocess":
        files.append(
            GeneratedFile(
                path="interop_bridge.py",
                language="python",
                role=FileRole.INTEROP,
                content=_subprocess_bridge(context, names),
            )
        )
        notes = "subprocess JSON-lines bridge; requires built target binary"
    else:
        files.append(
            GeneratedFile(
                path="interop_bridge.py",
                language="python",
                role=FileRole.INTEROP,
                content=_binding_bridge(context, names),
            )
        )
        if context.target == "rust":
            files.append(
                GeneratedFile(
                    path="Cargo.toml", language="rust", role=FileRole.CONFIG,
                    content='[lib]\nname = "migrated_component"\ncrate-type = ["cdylib"]\n\n[package]\nname = "migrated_component"\nversion = "0.1.0"\nedition = "2021"\n',
                )
            )
        notes = "ctypes binding bridge; requires cdylib/c-shared build with run_json export"
    return InteropPlan(strategy=strategy, files=files, notes=notes)
