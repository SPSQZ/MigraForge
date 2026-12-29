import ast
import sys
from pathlib import Path
from typing import List, Set

from schemas import ClassInfo, FileAnalysis, FunctionInfo
from repository_intelligence.multi_lang import detect_platform_flags

STDLIB_MODULES: Set[str] = set(getattr(sys, "stdlib_module_names", set()))


def _unparse(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _extract_calls(func_node: ast.AST) -> List[str]:
    calls: Set[str] = set()
    for node in ast.walk(func_node):
        if isinstance(node, ast.Call):
            name = _unparse(node.func)
            if name:
                calls.add(name)
    return sorted(calls)


def _build_function_info(node: ast.FunctionDef | ast.AsyncFunctionDef) -> FunctionInfo:
    args = [arg.arg for arg in node.args.args]
    return FunctionInfo(
        name=node.name,
        args=args,
        returns=_unparse(node.returns),
        start_line=node.lineno,
        end_line=getattr(node, "end_lineno", node.lineno),
        calls=_extract_calls(node),
    )


def parse_python_file(meta: dict) -> FileAnalysis:
    path: Path = meta["abs_path"]
    source = path.read_text(encoding="utf-8", errors="ignore")

    imports: Set[str] = set()
    external_deps: Set[str] = set()
    functions: List[FunctionInfo] = []
    classes: List[ClassInfo] = []

    try:
        tree = ast.parse(source, filename=meta["path"])
    except SyntaxError:
        return FileAnalysis(
            path=meta["path"],
            language=meta["language"],
            size_bytes=meta["size_bytes"],
            line_count=meta["line_count"],
        )

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                imports.add(mod)
                root_pkg = mod.split(".")[0]
                if root_pkg not in STDLIB_MODULES:
                    external_deps.add(root_pkg)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module)
                root_pkg = node.module.split(".")[0]
                if node.level == 0 and root_pkg not in STDLIB_MODULES:
                    external_deps.add(root_pkg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(_build_function_info(node))
        elif isinstance(node, ast.ClassDef):
            methods = [
                _build_function_info(item)
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            bases = [b for b in (_unparse(base) for base in node.bases) if b]
            classes.append(
                ClassInfo(
                    name=node.name,
                    bases=bases,
                    methods=methods,
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                )
            )

    return FileAnalysis(
        path=meta["path"],
        language=meta["language"],
        size_bytes=meta["size_bytes"],
        line_count=meta["line_count"],
        imports=sorted(imports),
        external_dependencies=sorted(external_deps),
        functions=functions,
        classes=classes,
        platform_flags=detect_platform_flags(source, ext=".py"),
        defined_symbols=sorted([fn.name for fn in functions] + [cls.name for cls in classes]),
    )
