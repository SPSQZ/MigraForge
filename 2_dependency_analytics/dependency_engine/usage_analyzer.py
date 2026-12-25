"""Static Python AST usage analyzer for extracting imports and library operations."""

from __future__ import annotations

import ast
import sys
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from schemas import LibraryUsage, ScopeInput, SourceFileInput, UsageAnalysisReport

IMPORT_TO_PACKAGE: dict[str, str] = {
    "pil": "pillow",
    "pillow": "pillow",
    "cv2": "opencv-python",
    "sklearn": "scikit-learn",
    "yaml": "pyyaml",
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
    "dateutil": "python-dateutil",
    "crypto": "pycryptodome",
    "serial": "pyserial",
    "wx": "wxpython",
}

STDLIB_MODULES: frozenset[str] = frozenset(m.lower() for m in sys.stdlib_module_names)


def normalize_package_name(import_root: str) -> str:
    """Normalize a Python top-level import name to its ecosystem package name."""
    lower = import_root.strip().lower()
    return IMPORT_TO_PACKAGE.get(lower, lower)


def _is_stdlib(import_root: str) -> bool:
    return import_root.strip().lower() in STDLIB_MODULES


def _extract_root_and_chain(node: ast.AST) -> tuple[str | None, list[str]]:
    """Return (root_name, [attr1, attr2, ...]) for nested Attribute/Name/Call nodes."""
    attrs: list[str] = []
    cur: ast.AST = node
    while True:
        if isinstance(cur, ast.Attribute):
            attrs.append(cur.attr)
            cur = cur.value
        elif isinstance(cur, ast.Call):
            cur = cur.func
        elif isinstance(cur, ast.Subscript):
            cur = cur.value
        elif isinstance(cur, ast.Name):
            attrs.reverse()
            return cur.id, attrs
        else:
            return None, []


class _FileUsageVisitor(ast.NodeVisitor):
    def __init__(self, file_path: str) -> None:
        self.file_path = file_path
        # local alias -> (package, import_root, symbol_prefix_or_none)
        self.alias_map: dict[str, tuple[str, str, str | None]] = {}
        # variable assigned from a library call -> package
        self.var_origin: dict[str, str] = {}
        self.packages: dict[str, dict] = defaultdict(
            lambda: {
                "import_names": set(),
                "aliases": set(),
                "operations": set(),
                "is_stdlib": False,
                "call_sites": 0,
            }
        )

    def _register(self, import_root: str, local_name: str, symbol: str | None = None) -> None:
        pkg = normalize_package_name(import_root)
        entry = self.packages[pkg]
        entry["import_names"].add(import_root)
        if local_name != import_root:
            entry["aliases"].add(local_name)
        entry["is_stdlib"] = _is_stdlib(import_root)
        self.alias_map[local_name] = (pkg, import_root, symbol)
        self.var_origin.pop(local_name, None)

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        aliases, origins = self.alias_map.copy(), self.var_origin.copy()
        args = node.args
        for param in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]:
            if param:
                self.alias_map.pop(param.arg, None)
                self.var_origin.pop(param.arg, None)
        self.generic_visit(node)
        self.alias_map, self.var_origin = aliases, origins

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            root = alias.name.split(".")[0]
            local = alias.asname or root
            self._register(root, local)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level and node.level > 0:
            # Skip relative local package imports.
            return
        if not node.module:
            return
        root = node.module.split(".")[0]
        for alias in node.names:
            local = alias.asname or alias.name
            self._register(root, local, symbol=alias.name)
        self.generic_visit(node)

    def _record_call_target(self, expr: ast.AST) -> str | None:
        """Analyze a Call/Attribute expression, recording ops; return resolved package."""
        root, attrs = _extract_root_and_chain(expr)
        if root is None:
            return None

        if root in self.alias_map:
            pkg, _import_root, symbol = self.alias_map[root]
            entry = self.packages[pkg]
            entry["call_sites"] += 1
            if symbol and attrs:
                # e.g., Image.open(...) -> record "Image.open" or leaf ops cleanly
                for attr in attrs:
                    entry["operations"].add(attr)
            elif symbol:
                entry["operations"].add(symbol)
            else:
                for attr in attrs:
                    entry["operations"].add(attr)
            return pkg

        if root in self.var_origin:
            pkg = self.var_origin[root]
            entry = self.packages[pkg]
            if attrs:
                entry["call_sites"] += 1
                for attr in attrs:
                    entry["operations"].add(attr)
            return pkg

        return None

    def _infer_expr_package(self, expr: ast.AST) -> str | None:
        root, _ = _extract_root_and_chain(expr)
        if root in self.alias_map:
            return self.alias_map[root][0]
        if root in self.var_origin:
            return self.var_origin[root]
        return None

    def _bind(self, target: ast.AST, pkg: str | None) -> None:
        if isinstance(target, ast.Name):
            self.alias_map.pop(target.id, None)
            if pkg:
                self.var_origin[target.id] = pkg
            else:
                self.var_origin.pop(target.id, None)

    def visit_Assign(self, node: ast.Assign) -> None:
        self.generic_visit(node)
        pkg = self._infer_expr_package(node.value)
        for target in node.targets:
            self._bind(target, pkg)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.generic_visit(node)
        if node.value is not None:
            self._bind(node.target, self._infer_expr_package(node.value))

    def visit_Call(self, node: ast.Call) -> None:
        self._record_call_target(node.func)
        # Each nested call is a distinct site. Attribute visits only add to the set.
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        # Capture non-call attribute access (e.g., constants like np.pi or pd.NA).
        pkg = self._infer_expr_package(node)
        if pkg:
            self.packages[pkg]["operations"].add(node.attr)
        self.generic_visit(node)


def analyze_sources(files: Iterable[SourceFileInput]) -> UsageAnalysisReport:
    """Analyze Python source snippets and return grouped external & stdlib usage."""
    merged: dict[str, dict] = defaultdict(
        lambda: {
            "import_names": set(),
            "aliases": set(),
            "operations": set(),
            "is_stdlib": False,
            "files": set(),
            "call_sites": 0,
        }
    )
    parse_errors: list[dict[str, str]] = []
    warnings: list[str] = []
    analyzed = 0

    for src in files:
        analyzed += 1
        try:
            tree = ast.parse(src.content, filename=src.path)
        except SyntaxError as exc:
            parse_errors.append(
                {
                    "file": src.path,
                    "error": f"SyntaxError at line {exc.lineno}: {exc.msg}",
                }
            )
            continue

        visitor = _FileUsageVisitor(src.path)
        visitor.visit(tree)

        for pkg, info in visitor.packages.items():
            target = merged[pkg]
            target["import_names"].update(info["import_names"])
            target["aliases"].update(info["aliases"])
            target["operations"].update(info["operations"])
            target["is_stdlib"] = info["is_stdlib"]
            target["files"].add(src.path)
            target["call_sites"] += info["call_sites"]

    external: list[LibraryUsage] = []
    stdlib: list[LibraryUsage] = []

    for pkg in sorted(merged):
        info = merged[pkg]
        usage = LibraryUsage(
            package=pkg,
            import_names=sorted(info["import_names"]),
            aliases=sorted(info["aliases"]),
            operations=sorted(info["operations"]),
            is_stdlib=bool(info["is_stdlib"]),
            files=sorted(info["files"]),
            call_sites=info["call_sites"],
        )
        if usage.is_stdlib:
            stdlib.append(usage)
        else:
            external.append(usage)

    if any(p.package == "pandas" for p in external):
        warnings.append(
            "Static AST analysis captures observed method names, not dynamic runtime pandas expressions."
        )
    if parse_errors:
        warnings.append(f"{len(parse_errors)} file(s) could not be parsed and were skipped.")

    return UsageAnalysisReport(
        files_analyzed=analyzed,
        external_dependencies=external,
        stdlib_dependencies=stdlib,
        parse_errors=parse_errors,
        warnings=warnings,
    )


def analyze_scope_usage(scope: ScopeInput) -> UsageAnalysisReport:
    """Analyze a Member 1 ScopeInput, merging explicitly extracted deps if files are omitted."""
    report = analyze_sources(scope.files)
    seen = {u.package for u in report.external_dependencies} | {
        u.package for u in report.stdlib_dependencies
    }
    for raw_dep in scope.extracted_dependencies:
        pkg = normalize_package_name(raw_dep)
        if pkg not in seen:
            is_std = _is_stdlib(raw_dep)
            usage = LibraryUsage(
                package=pkg,
                import_names=[raw_dep],
                is_stdlib=is_std,
            )
            if is_std:
                report.stdlib_dependencies.append(usage)
            else:
                report.external_dependencies.append(usage)
            seen.add(pkg)
    return report


def load_source_files_from_disk(paths: Iterable[Path]) -> list[SourceFileInput]:
    """Helper to read Python files from disk into SourceFileInput items."""
    items: list[SourceFileInput] = []
    for path in paths:
        items.append(
            SourceFileInput(
                path=path.name,
                content=path.read_text(encoding="utf-8"),
            )
        )
    return items
