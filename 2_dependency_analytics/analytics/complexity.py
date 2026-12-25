"""Static code complexity indicators for Python source files."""

from __future__ import annotations

import ast
from collections.abc import Iterable

from schemas import CodeComplexityMetrics, SourceFileInput

_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.ExceptHandler,
    ast.IfExp,
    ast.comprehension,
)


def _node_cyclomatic(node: ast.AST) -> int:
    """Compute approximate McCabe cyclomatic complexity for a function or module."""
    score = 1
    for child in ast.walk(node):
        if isinstance(child, _BRANCH_NODES):
            score += 1
        elif isinstance(child, ast.BoolOp):
            score += max(0, len(child.values) - 1)
    return score


def analyze_python_complexity(
    files: Iterable[SourceFileInput],
    external_dependency_count: int = 0,
) -> CodeComplexityMetrics:
    """Compute LOC, structure counts, and approximate cyclomatic complexity."""
    total_lines = 0
    non_empty = 0
    comment_lines = 0
    function_count = 0
    class_count = 0
    func_complexities: list[int] = []

    for src in files:
        lines = src.content.splitlines()
        total_lines += len(lines)
        for line in lines:
            stripped = line.strip()
            if stripped:
                non_empty += 1
                if stripped.startswith("#"):
                    comment_lines += 1

        try:
            tree = ast.parse(src.content, filename=src.path)
        except SyntaxError:
            continue

        local_funcs = 0
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                function_count += 1
                local_funcs += 1
                func_complexities.append(_node_cyclomatic(node))
            elif isinstance(node, ast.ClassDef):
                class_count += 1

        if local_funcs == 0 and tree.body:
            func_complexities.append(_node_cyclomatic(tree))

    avg_cc = round(sum(func_complexities) / len(func_complexities), 2) if func_complexities else 0.0
    max_cc = max(func_complexities) if func_complexities else 0

    if max_cc <= 6 and avg_cc <= 4.0:
        maintainability = "high"
    elif max_cc <= 12 and avg_cc <= 8.0:
        maintainability = "medium"
    else:
        maintainability = "low"

    return CodeComplexityMetrics(
        lines_of_code=total_lines,
        non_empty_lines=non_empty,
        comment_lines=comment_lines,
        function_count=function_count,
        class_count=class_count,
        avg_cyclomatic_complexity=avg_cc,
        max_cyclomatic_complexity=max_cc,
        external_dependency_count=external_dependency_count,
        maintainability_indicator=maintainability,
    )
