from __future__ import annotations

from typing import Any

from ..shared.schemas import EquivalenceCheck


def compare_values(expected: Any, actual: Any, tolerance: float | None = None, path: str = "$") -> tuple[bool, str | None]:
    if isinstance(expected, bool) or isinstance(actual, bool):
        if isinstance(expected, bool) and isinstance(actual, bool) and expected == actual:
            return True, None
        return False, f"{path}: boolean mismatch (expected={expected!r}, actual={actual!r})"
    if expected is None or actual is None:
        ok = expected is None and actual is None
        return (True, None) if ok else (False, f"{path}: null mismatch (expected={expected!r}, actual={actual!r})")
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if tolerance is not None:
            ok = abs(float(expected) - float(actual)) <= tolerance
        else:
            ok = expected == actual
        return (True, None) if ok else (False, f"{path}: numeric mismatch (expected={expected!r}, actual={actual!r})")
    if isinstance(expected, str) and isinstance(actual, str):
        return (True, None) if expected == actual else (False, f"{path}: string mismatch")
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return False, f"{path}: length mismatch ({len(expected)} vs {len(actual)})"
        for i, (e, a) in enumerate(zip(expected, actual)):
            ok, err = compare_values(e, a, tolerance, f"{path}[{i}]")
            if not ok:
                return False, err
        return True, None
    if isinstance(expected, dict) and isinstance(actual, dict):
        if set(expected.keys()) != set(actual.keys()):
            return False, f"{path}: keys mismatch ({sorted(expected)} vs {sorted(actual)})"
        for k in expected:
            ok, err = compare_values(expected[k], actual[k], tolerance, f"{path}.{k}")
            if not ok:
                return False, err
        return True, None
    if expected == actual:
        return True, None
    return False, f"{path}: value mismatch (expected={expected!r}, actual={actual!r})"


def check_equivalence(
    test_id: str,
    expected: Any,
    actual: Any,
    tolerance: float | None = None,
) -> EquivalenceCheck:
    ok, err = compare_values(expected, actual, tolerance)
    return EquivalenceCheck(
        test_id=test_id,
        expected=expected,
        actual=actual,
        match=ok,
        tolerance=tolerance,
        error=err,
    )
