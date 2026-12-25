from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from .shared.schemas import ExperimentConfig, InterfaceContract, ScopeItem, TargetSpec


@dataclass
class SourceFile:
    path: str
    content: str
    language: str = "python"


@dataclass
class MigrationContext:
    experiment_id: str
    target: str
    build_system: str
    source_files: list[SourceFile] = field(default_factory=list)
    interface_contracts: list[InterfaceContract] = field(default_factory=list)
    scope: list[ScopeItem] = field(default_factory=list)
    external_dependencies: dict[str, str] = field(default_factory=dict)
    dependency_mapping: dict[str, str] = field(default_factory=dict)
    constraints_text: str = ""
    target_info: str = ""
    rendered: str = ""

    def to_prompt_text(self) -> str:
        parts = [
            f"EXPERIMENT: {self.experiment_id}",
            f"TARGET: {self.target} ({self.build_system})",
            f"TARGET INFO: {self.target_info}",
            f"CONSTRAINTS: {self.constraints_text}",
            "",
            "=== INTERFACE CONTRACTS ===",
        ]
        for c in self.interface_contracts:
            parts.append(f"{c.name}: {c.signature} | inputs={[i.name + ':' + i.data_type for i in c.inputs]} | outputs={[o.name + ':' + o.data_type for o in c.outputs]}")
        parts.append("\n=== DEPENDENCY MAPPING ===")
        for src, repl in sorted(self.dependency_mapping.items()):
            parts.append(f"{src} -> {repl}")
        parts.append("\n=== EXTERNAL DEPENDENCY USAGE ===")
        for mod, mapped in sorted(self.external_dependencies.items()):
            parts.append(f"import {mod} (mapped to {mapped})")
        parts.append("\n=== SOURCE FILES ===")
        for sf in self.source_files:
            parts.append(f"--- FILE {sf.path} ---\n{sf.content}\n--- END FILE ---")
        return "\n".join(parts)


IMPORT_RE = re.compile(r"^\s*(?:import\s+([A-Za-z0-9_.]+)|from\s+([A-Za-z0-9_.]+)\s+import)", re.MULTILINE)
STDLIB_HINTS = {"os", "sys", "math", "json", "re", "time", "typing", "dataclasses", "collections", "pathlib", "functools", "itertools"}


class ContextBuilder:
    """Assembles LLM context from scope, source files, contracts and dependency maps."""

    def build(
        self,
        config: ExperimentConfig,
        target: TargetSpec,
        workspace: Path | None = None,
    ) -> MigrationContext:
        root = (workspace or Path(config.repository_ref)).resolve()
        lang = str(target.language)
        dep_map = dict(config.dependency_mapping.get(lang, {}))

        scope_paths = {s.path for s in config.scope}
        files: list[SourceFile] = []
        if root.is_dir():
            candidates = (
                [root / p for p in sorted(scope_paths)]
                if scope_paths
                else sorted(root.rglob("*.py"))
            )
            for path in candidates:
                if not path.is_file():
                    continue
                try:
                    rel = str(path.relative_to(root))
                except ValueError:
                    continue
                if ".." in Path(rel).parts or "__pycache__" in path.parts:
                    continue
                if path.suffix not in {".py", ".txt", ".md", ".json"}:
                    continue
                if path.suffix == ".py" and scope_paths and rel not in scope_paths and not any(
                    str(p).startswith(rel) or rel.startswith(str(p)) for p in scope_paths
                ):
                    continue
                files.append(SourceFile(path=rel, content=path.read_text(encoding="utf-8", errors="replace")))

        imports: set[str] = set()
        for sf in files:
            if sf.path.endswith(".py"):
                try:
                    ast.parse(sf.content)
                except SyntaxError:
                    pass
                for m in IMPORT_RE.findall(sf.content):
                    top = (m[0] or m[1]).split(".")[0]
                    if top and top not in STDLIB_HINTS:
                        imports.add(top)

        external = {mod: dep_map.get(mod, "no replacement found") for mod in sorted(imports)}
        constraints = config.constraints
        ctx = MigrationContext(
            experiment_id=config.experiment_id,
            target=lang,
            build_system=str(target.build_system.value if target.build_system else ("cargo" if lang == "rust" else "go modules")),
            source_files=files,
            interface_contracts=config.interface_contracts,
            scope=config.scope,
            external_dependencies=external,
            dependency_mapping=dep_map,
            constraints_text=(
                f"repair_budget={constraints.repair_budget}, build_timeout={constraints.build_timeout_s}s, "
                f"test_timeout={constraints.test_timeout_s}s, memory={constraints.memory_mb}MB, cpus={constraints.cpus}"
            ),
            target_info=f"interop_strategy={target.interop_strategy.value}",
        )
        ctx.rendered = ctx.to_prompt_text()
        return ctx
