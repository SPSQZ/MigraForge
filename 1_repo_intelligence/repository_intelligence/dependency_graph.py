from __future__ import annotations

import posixpath
import re
from pathlib import Path
from typing import Dict, List

import networkx as nx

from schemas import DependencyGraph, FileAnalysis, GraphEdge, GraphNode

_IDENT_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]{2,})\b")
_GENERIC_SYMBOLS = {
    "Program", "Main", "App", "Index", "Utils", "Util", "Helper", "Helpers",
    "Config", "Settings", "Startup", "Base", "Test", "Tests", "Module",
    "Service", "Controller", "Model", "View", "Data", "Error", "Exception",
    "Result", "State", "Context", "Manager", "Handler", "Common", "Constants",
}


def _module_to_path_map(files: List[FileAnalysis]) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    for f in files:
        if f.path.endswith(".py"):
            mod = f.path[:-3].replace("/", ".")
            mapping[mod] = f.path
            if mod.endswith(".__init__"):
                mapping[mod[: -len(".__init__")]] = f.path
    return mapping


def _resolve_relative_js(src_path: str, spec: str, path_set: set[str]) -> str | None:
    if not spec.startswith("."):
        return None
    base_dir = posixpath.dirname(src_path)
    joined = posixpath.normpath(posixpath.join(base_dir, spec))
    for candidate in (
        joined,
        f"{joined}.ts",
        f"{joined}.tsx",
        f"{joined}.js",
        f"{joined}.jsx",
        f"{joined}.mjs",
        f"{joined}/index.ts",
        f"{joined}/index.tsx",
        f"{joined}/index.js",
    ):
        if candidate in path_set:
            return candidate
    return None


def _resolve_cpp_include(src_path: str, inc: str, path_set: set[str], basename_map: dict[str, str]) -> str | None:
    base_dir = posixpath.dirname(src_path)
    joined = posixpath.normpath(posixpath.join(base_dir, inc))
    if joined in path_set:
        return joined
    if inc in path_set:
        return inc
    return basename_map.get(Path(inc).name)


def build_dependency_graph(
    files: List[FileAnalysis],
    *,
    root: Path | None = None,
) -> tuple[nx.DiGraph, DependencyGraph]:
    G = nx.DiGraph()
    mod_map = _module_to_path_map(files)
    path_set = {f.path for f in files}
    basename_map = {Path(f.path).name: f.path for f in files}

    # Symbol -> defining file(s) for C#, Java, Kotlin, Go, C++ cross-file references.
    symbol_owners: dict[str, list[str]] = {}
    for f in files:
        G.add_node(f.path, label=f.path, node_type="file", language=f.language)
        if f.language in {"C#", "Java", "Kotlin"}:
            for sym in f.defined_symbols:
                if sym not in _GENERIC_SYMBOLS:
                    symbol_owners.setdefault(sym, []).append(f.path)
            stem = Path(f.path).stem
            if stem and not stem.endswith(".xaml") and stem not in _GENERIC_SYMBOLS:
                symbol_owners.setdefault(stem, []).append(f.path)

    # Stem map for Rust `mod foo;`
    rs_stem_map = {
        f"{posixpath.dirname(f.path)}/{Path(f.path).stem}".lstrip("/"): f.path
        for f in files
        if f.language == "Rust"
    }

    for f in files:
        internal_roots: set[str] = set()
        external_roots: set[str] = set()

        if f.language == "Python":
            for imp in f.imports:
                target_path = mod_map.get(imp)
                if not target_path:
                    for mod_name, path in mod_map.items():
                        if mod_name == imp or mod_name.endswith(f".{imp}"):
                            target_path = path
                            break
                root_pkg = imp.split(".")[0]
                if target_path:
                    internal_roots.add(root_pkg)
                    if target_path != f.path:
                        G.add_edge(f.path, target_path, relation="imports")
                elif root_pkg in f.external_dependencies:
                    external_roots.add(root_pkg)
                    ext_id = f"ext:{root_pkg}"
                    if not G.has_node(ext_id):
                        G.add_node(ext_id, label=root_pkg, node_type="external", language=None)
                    G.add_edge(f.path, ext_id, relation="depends_on")
            f.external_dependencies = sorted(
                dep for dep in f.external_dependencies if dep not in internal_roots or dep in external_roots
            )

        elif f.language in {"JavaScript", "TypeScript"}:
            for imp in f.imports:
                target_path = _resolve_relative_js(f.path, imp, path_set)
                if target_path and target_path != f.path:
                    G.add_edge(f.path, target_path, relation="imports")
                elif not imp.startswith((".", "/", "node:")):
                    pkg = "/".join(imp.split("/")[:2]) if imp.startswith("@") else imp.split("/")[0]
                    if pkg in f.external_dependencies:
                        ext_id = f"ext:{pkg}"
                        if not G.has_node(ext_id):
                            G.add_node(ext_id, label=pkg, node_type="external", language=None)
                        G.add_edge(f.path, ext_id, relation="depends_on")

        elif f.language in {"C", "C++"}:
            for imp in f.imports:
                target_path = _resolve_cpp_include(f.path, imp, path_set, basename_map)
                if target_path and target_path != f.path:
                    G.add_edge(f.path, target_path, relation="includes")
            for dep in f.external_dependencies:
                ext_id = f"ext:{dep}"
                if not G.has_node(ext_id):
                    G.add_node(ext_id, label=dep, node_type="external", language=None)
                G.add_edge(f.path, ext_id, relation="depends_on")

        elif f.language == "Rust":
            src_dir = posixpath.dirname(f.path)
            for imp in f.imports:
                if imp.startswith("mod:"):
                    mod_name = imp[4:]
                    key = f"{src_dir}/{mod_name}".lstrip("/")
                    target = rs_stem_map.get(key) or rs_stem_map.get(f"{key}/mod")
                    if target and target != f.path:
                        G.add_edge(f.path, target, relation="mod")
                elif imp.startswith("crate::"):
                    parts = imp.split("::")
                    if len(parts) >= 2:
                        mod_name = parts[1].strip("{},* ")
                        target = next(
                            (p for k, p in rs_stem_map.items() if k.endswith(f"/{mod_name}") or k == mod_name),
                            None,
                        )
                        if target and target != f.path:
                            G.add_edge(f.path, target, relation="uses")
            for dep in f.external_dependencies:
                ext_id = f"ext:{dep}"
                if not G.has_node(ext_id):
                    G.add_node(ext_id, label=dep, node_type="external", language=None)
                G.add_edge(f.path, ext_id, relation="depends_on")

        elif f.language == "Go":
            for dep in f.external_dependencies:
                short = dep.split("/")[-1]
                ext_id = f"ext:{dep}"
                if not G.has_node(ext_id):
                    G.add_node(ext_id, label=short, node_type="external", language=None)
                G.add_edge(f.path, ext_id, relation="depends_on")
            for imp in f.imports:
                # Match local repo packages by suffix directory path.
                if "." not in imp.split("/")[0]:
                    continue
                suffix = "/".join(imp.split("/")[2:])
                if suffix:
                    for other in files:
                        if other.language == "Go" and posixpath.dirname(other.path) == suffix and other.path != f.path:
                            G.add_edge(f.path, other.path, relation="imports")

        elif f.language == "XAML":
            # Link Foo.xaml -> Foo.xaml.cs code-behind cleanly.
            cs_sibling = f"{f.path}.cs"
            if cs_sibling in path_set:
                G.add_edge(f.path, cs_sibling, relation="code_behind")

        elif f.language in {"C#", "Java", "Kotlin"}:
            # Resolve same-namespace / cross-file type references directly from file content.
            if root is not None:
                abs_file = root / f.path
                if abs_file.is_file():
                    text = abs_file.read_text(encoding="utf-8", errors="ignore")
                    # Strip single-line comments lightly to reduce false positives.
                    text_no_comments = re.sub(r"//.*", "", text)
                    referenced = set(_IDENT_RE.findall(text_no_comments))
                    for sym in referenced:
                        owners = symbol_owners.get(sym, [])
                        for owner in owners:
                            if owner != f.path:
                                G.add_edge(f.path, owner, relation="references")
            # Prune internal namespace roots (e.g., ScreenPano) from external deps.
            local_ns = {other.namespace.split(".")[0] for other in files if other.namespace}
            f.external_dependencies = sorted(d for d in f.external_dependencies if d not in local_ns)
            for dep in f.external_dependencies:
                ext_id = f"ext:{dep}"
                if not G.has_node(ext_id):
                    G.add_node(ext_id, label=dep, node_type="external", language=None)
                G.add_edge(f.path, ext_id, relation="depends_on")

    nodes = [
        GraphNode(
            id=n,
            label=data.get("label", n),
            node_type=data.get("node_type", "file"),
            language=data.get("language"),
        )
        for n, data in G.nodes(data=True)
    ]
    edges = [
        GraphEdge(source=u, target=v, relation=data.get("relation", "imports"))
        for u, v, data in G.edges(data=True)
    ]
    return G, DependencyGraph(nodes=nodes, edges=edges)
