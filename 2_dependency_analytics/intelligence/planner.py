"""Multi-language Migration Intelligence planner, blocker analyzer, test generator & ROI estimator."""

from __future__ import annotations

import os
from collections import deque
from typing import Any

import httpx

from dependency_engine.seed_catalog import get_seed_candidates
from schemas import CostAssumptions, PriorityPreset, ROIPriorities

from .catalog import (
    PLATFORM_BLOCKERS,
    TRANSITION_DEPENDENCY_MAPS,
    determine_verification_mode,
    recommend_targets,
)

_PRIORITY_HOURS_MULT = {"low": 16, "medium": 40, "high": 80}


def _match_target_key(target: str) -> str:
    lower = target.strip().lower()
    if "avalonia" in lower:
        return "c# avalonia"
    if "fastapi" in lower:
        return "fastapi"
    if "fastify" in lower:
        return "fastify"
    if "django" in lower:
        return "django"
    if "kotlin" in lower:
        return "kotlin"
    if "typescript" in lower or lower == "ts":
        return "typescript"
    if "c++" in lower or lower == "cpp":
        return "c++"
    if "c#" in lower or "csharp" in lower:
        return "c#"
    if "rust" in lower:
        return "rust"
    if lower == "go" or lower.startswith("go "):
        return "go"
    if "python" in lower:
        return "python"
    if "java" in lower:
        return "java"
    return lower


def _is_test_path(path: str) -> bool:
    low = path.lower()
    return (
        "test_" in low
        or "_test." in low
        or ".test." in low
        or ".spec." in low
        or "tests/" in low
        or ".tests/" in low
        or low.endswith("tests.cs")
    )


def _is_ui_or_entry(path: str, flags: list[str]) -> bool:
    low = path.lower()
    return (
        low.endswith((".xaml", ".xaml.cs", ".tsx", ".jsx", ".html"))
        or any(tok in low for tok in ("mainwindow", "window.", "app.", "program.", "main.", "server.", "routes."))
        or bool(set(flags) & {"wpf_ui", "winforms_ui", "win32_pinvoke", "flask", "fastapi", "express", "aspnet"})
    )


def _build_dependency_mappings(
    deps: list[str],
    primary_language: str,
    target_key: str,
    platform_flags: list[str],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    all_keys = list(deps)
    # Include critical platform frameworks explicitly if present.
    if "wpf_ui" in platform_flags and "system.windows" not in {d.lower() for d in all_keys}:
        all_keys.append("System.Windows")
    if "win32_pinvoke" in platform_flags and "system.runtime.interopservices" not in {d.lower() for d in all_keys}:
        all_keys.append("System.Runtime.InteropServices")

    for dep in all_keys:
        norm = dep.strip().lower()
        if norm in seen or not norm:
            continue
        seen.add(norm)

        # 1. Exact transition rule table (Flask->FastAPI, Go->Rust, C#->Avalonia/C++/Rust, JS->TS...)
        rule_hit = None
        for rule_dep, target_map in TRANSITION_DEPENDENCY_MAPS.items():
            if norm == rule_dep or norm.endswith(f"/{rule_dep}") or rule_dep in norm:
                if target_key in target_map:
                    rule_hit = target_map[target_key]
                    break
        if rule_hit:
            replacement, effort, note = rule_hit
            results.append(
                {
                    "source_dependency": dep,
                    "replacement": replacement,
                    "effort": effort,
                    "status": "gap" if "NO DIRECT EQUIVALENT" in replacement else "mapped",
                    "note": note,
                }
            )
            continue

        # 2. Reuse M2's curated seed catalog for Python -> Rust/Go/C++.
        if primary_language.lower() == "python" and target_key in {"rust", "go", "c++"}:
            seed_lang = "cpp" if target_key == "c++" else target_key
            cands = get_seed_candidates(norm, seed_lang)  # type: ignore[arg-type]
            if cands:
                top = cands[0]
                ver = f" {top.version}" if top.version else ""
                note = top.caveats[0] if top.caveats else top.description
                results.append(
                    {
                        "source_dependency": dep,
                        "replacement": f"{top.module_path or top.name}{ver}",
                        "effort": top.integration_effort,
                        "status": "mapped",
                        "note": note,
                    }
                )
                continue

        # 3. Same-language upgrades (Python->FastAPI, JS->TS, C#->Avalonia) keep ecosystem libs mostly intact.
        if (
            (primary_language.lower() == "python" and target_key in {"fastapi", "django"})
            or (primary_language.lower() == "javascript" and target_key in {"typescript", "fastify"})
            or (primary_language.lower() == "c#" and target_key == "c# avalonia")
            or (primary_language.lower() == "java" and target_key == "kotlin")
        ):
            results.append(
                {
                    "source_dependency": dep,
                    "replacement": f"{dep} (keep / verify typing & async compatibility)",
                    "effort": "low",
                    "status": "compatible",
                    "note": "Same-ecosystem transition allows reusing most existing packages after compatibility check.",
                }
            )
        else:
            results.append(
                {
                    "source_dependency": dep,
                    "replacement": f"Evaluate {target_key} equivalent (manual review)",
                    "effort": "medium",
                    "status": "review",
                    "note": f"No built-in mapping rule for '{dep}' → {target_key}; search target registry before porting.",
                }
            )
    return results


def _detect_blockers(
    selected_files: list[dict[str, Any]],
    target: str,
    target_key: str,
    dep_mappings: list[dict[str, Any]],
    target_recs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    flag_files: dict[str, list[str]] = {}
    for fa in selected_files:
        for fl in fa.get("platform_flags") or []:
            flag_files.setdefault(fl, []).append(fa["path"])

    for flag, info in PLATFORM_BLOCKERS.items():
        if flag not in flag_files:
            continue
        # Only raise WPF/WinForms lock-in as high when moving off WPF or to non-native target.
        sev = info["severity"]
        if flag == "wpf_ui" and target_key == "c++":
            sev = "medium"
        if flag == "async_io" and target_key in {"fastapi", "rust", "go"}:
            sev = "medium"
        blockers.append(
            {
                "id": flag,
                "title": info["title"],
                "severity": sev,
                "files": sorted(set(flag_files[flag])),
                "detail": info["detail"],
                "mitigation": info["mitigation"],
            }
        )

    # Flag explicit target mismatch from the smart target matrix.
    rec = next((r for r in target_recs if _match_target_key(r["id"]) == target_key), None)
    if rec and rec.get("fit") == "poor":
        blockers.append(
            {
                "id": "target_mismatch",
                "title": f"Target Fit Warning: {target}",
                "severity": "high",
                "files": [f["path"] for f in selected_files[:6]],
                "detail": rec["reason"],
                "mitigation": "Consider a closer same-family target or restrict scope to pure headless logic files.",
            }
        )

    # Flag unmapped / gap dependencies.
    gaps = [m for m in dep_mappings if m["status"] == "gap"]
    if gaps:
        blockers.append(
            {
                "id": "dep_gaps",
                "title": f"{len(gaps)} Dependency(ies) Have No Direct Replacement",
                "severity": "high",
                "files": [],
                "detail": ", ".join(g["source_dependency"] for g in gaps),
                "mitigation": "Wrap behind clean adapter interfaces and isolate platform-specific code.",
            }
        )

    return blockers


def _build_phased_plan(
    selected_files: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    primary_language: str,
    target: str,
    blockers: list[dict[str, Any]],
    has_existing_tests: bool,
) -> list[dict[str, Any]]:
    selected_set = {f["path"] for f in selected_files}
    # Compute internal dependency depth & fan-in inside selected scope.
    outgoing: dict[str, set[str]] = {p: set() for p in selected_set}
    incoming: dict[str, set[str]] = {p: set() for p in selected_set}
    for e in edges:
        src, dst = e.get("source"), e.get("target")
        if src in selected_set and dst in selected_set and src != dst:
            outgoing[src].add(dst)
            incoming[dst].add(src)

    # Kahn topological ordering hint (breaks cycles gracefully).
    order_rank: dict[str, int] = {}
    indeg = {p: len(outgoing[p]) for p in selected_set}
    q = deque(sorted(p for p, d in indeg.items() if d == 0))
    idx = 0
    while q:
        node = q.popleft()
        order_rank[node] = idx
        idx += 1
        for caller in sorted(incoming[node]):
            indeg[caller] -= 1
            if indeg[caller] == 0:
                q.append(caller)
    for p in sorted(selected_set):
        order_rank.setdefault(p, idx)

    phase1_leaf: list[str] = []
    phase2_core: list[str] = []
    phase3_boundary: list[str] = []

    for fa in sorted(selected_files, key=lambda x: order_rank.get(x["path"], 999)):
        p = fa["path"]
        if _is_test_path(p):
            continue
        flags = fa.get("platform_flags") or []
        if _is_ui_or_entry(p, flags) or (len(incoming[p]) >= 3 and len(selected_files) >= 5):
            phase3_boundary.append(p)
        elif len(outgoing[p]) == 0 and len(fa.get("external_dependencies") or []) <= 1:
            phase1_leaf.append(p)
        else:
            phase2_core.append(p)

    # Keep small scopes tidy: if everything fell into boundary, pull least-coupled into Phase 2.
    if not phase1_leaf and not phase2_core and phase3_boundary:
        phase2_core = phase3_boundary
        phase3_boundary = []

    def _est_hours(paths: list[str], mult: float) -> tuple[int, int]:
        if not paths:
            return (0, 0)
        loc = sum(f.get("line_count", 0) for f in selected_files if f["path"] in paths)
        base = max(2.0, (loc / 70.0) * mult + len(paths) * 1.2)
        return (max(2, round(base * 0.7)), max(4, round(base * 1.3)))

    h0 = (2, 4) if has_existing_tests else (4, 8)
    h1 = _est_hours(phase1_leaf, 1.0)
    h2 = _est_hours(phase2_core, 1.4)
    h3 = _est_hours(phase3_boundary, 2.0)
    h4 = (2, 6)

    phases: list[dict[str, Any]] = [
        {
            "phase": 0,
            "title": "Prep, Seams & Baseline Safety Net",
            "risk": "low",
            "hours_min": h0[0],
            "hours_max": h0[1],
            "files": sorted(f["path"] for f in selected_files if _is_test_path(f["path"])),
            "rationale": "Capture current inputs/outputs and define clean interface contracts before changing production code.",
            "tasks": [
                f"Create a dedicated branch and baseline tag for the {primary_language} → {target} migration.",
                "Lock characterization tests on public functions/routes (see generated validation test suite)."
                if not has_existing_tests
                else "Run existing test suite to establish a green baseline before porting.",
                "Freeze external API / data-format contracts and error-code mappings.",
            ],
            "rollback": "No production code touched yet; discard branch if blockers outweigh ROI.",
        }
    ]

    if phase1_leaf:
        phases.append(
            {
                "phase": 1,
                "title": "Port Pure / Leaf Modules First",
                "risk": "low",
                "hours_min": h1[0],
                "hours_max": h1[1],
                "files": phase1_leaf,
                "rationale": "These files have zero internal dependencies within scope — ideal low-risk pilot to prove build tooling and conventions.",
                "tasks": [
                    f"Set up target project scaffold/manifest for {target}.",
                    f"Translate leaf module(s): {', '.join(phase1_leaf[:6])}{'...' if len(phase1_leaf) > 6 else ''}.",
                    "Verify parity against Phase 0 characterization tests.",
                ],
                "rollback": "Revert pilot modules without impacting callers or UI/API entrypoints.",
            }
        )

    if phase2_core:
        phases.append(
            {
                "phase": 2,
                "title": "Migrate Core Business & Data Logic",
                "risk": "medium",
                "hours_min": h2[0],
                "hours_max": h2[1],
                "files": phase2_core,
                "rationale": "Ports domain logic and mapped third-party dependencies after leaf utilities are already verified.",
                "tasks": [
                    f"Replace mapped dependencies for {target} (see Compatibility tab for exact gaps).",
                    f"Migrate core module(s): {', '.join(phase2_core[:6])}{'...' if len(phase2_core) > 6 else ''}.",
                    "Add explicit error handling, bounds/null checks, and typed data models.",
                ],
                "rollback": "Keep legacy module behind a feature flag or adapter interface.",
            }
        )

    if phase3_boundary:
        high_blocker = any(b["severity"] == "high" for b in blockers)
        phases.append(
            {
                "phase": 3,
                "title": "Adapt Framework, API, UI & OS Boundaries",
                "risk": "high" if high_blocker else "medium",
                "hours_min": h3[0],
                "hours_max": h3[1],
                "files": phase3_boundary,
                "rationale": "Highest coupling layer (framework routes, UI views, Win32/OS interop, or hub entrypoints) — migrate last once core logic passes tests.",
                "tasks": [
                    "Wrap OS/framework-specific APIs behind thin adapters (e.g., capture, HTTP routing, UI events).",
                    f"Port boundary file(s): {', '.join(phase3_boundary[:6])}{'...' if len(phase3_boundary) > 6 else ''}.",
                    "Run end-to-end smoke, error-path, and manual UX verification.",
                ],
                "rollback": "Route traffic/entrypoint back to original runtime via toggle.",
            }
        )

    phases.append(
        {
            "phase": 4,
            "title": "Cutover, Validation & Cleanup",
            "risk": "low",
            "hours_min": h4[0],
            "hours_max": h4[1],
            "files": [],
            "rationale": "Only retire legacy code after full parity validation and real-workload checks pass.",
            "tasks": [
                "Execute the full generated Validation Test Suite and check zero regressions.",
                "Measure real latency/RAM on production-like inputs (do not rely on static estimates alone).",
                f"Archive or remove superseded {primary_language} files and update CI/docs.",
            ],
            "rollback": "Keep baseline tag for quick revert during rollout window.",
        }
    )

    return phases


def _build_validation_suite(
    selected_files: list[dict[str, Any]],
    primary_language: str,
    target: str,
    target_key: str,
    blockers: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str, str]:
    cases: list[dict[str, Any]] = []
    idx = 1
    for fa in selected_files[:10]:
        if _is_test_path(fa["path"]):
            continue
        funcs = fa.get("functions") or []
        classes = fa.get("classes") or []
        if funcs:
            for fn in funcs[:2]:
                cases.append(
                    {
                        "id": f"VAL-{idx:02d}",
                        "category": "Behavior Parity",
                        "file": fa["path"],
                        "symbol": fn["name"],
                        "description": f"Verify `{fn['name']}({', '.join(fn.get('args', []))})` returns identical outputs/types for representative valid inputs.",
                        "expected": "Exact match (or documented float tolerance) vs original implementation.",
                        "priority": "must",
                    }
                )
                idx += 1
        elif classes:
            cls = classes[0]
            cases.append(
                {
                    "id": f"VAL-{idx:02d}",
                    "category": "Contract Parity",
                    "file": fa["path"],
                    "symbol": cls["name"],
                    "description": f"Validate public state/behavior of `{cls['name']}` across construction, typical calls, and edge cases.",
                    "expected": "Equivalent state transitions and serialization shape.",
                    "priority": "must",
                }
            )
            idx += 1
        else:
            cases.append(
                {
                    "id": f"VAL-{idx:02d}",
                    "category": "Smoke Check",
                    "file": fa["path"],
                    "symbol": None,
                    "description": f"Confirm migrated replacement for `{fa['path']}` initializes cleanly and integrates with callers.",
                    "expected": "Zero build/runtime errors.",
                    "priority": "should",
                }
            )
            idx += 1

    # Add edge & error-handling check.
    cases.append(
        {
            "id": f"VAL-{idx:02d}",
            "category": "Boundary & Error Mapping",
            "file": "scope-wide",
            "symbol": None,
            "description": "Test empty, null/nil, zero-length, and malformed inputs — verify controlled errors instead of panics/crashes.",
            "expected": "Consistent error type/HTTP status/message matching baseline contract.",
            "priority": "must",
        }
    )
    idx += 1

    # Add blocker-specific validation checks.
    for b in blockers[:4]:
        cases.append(
            {
                "id": f"VAL-{idx:02d}",
                "category": "Compatibility Risk",
                "file": b["files"][0] if b["files"] else "scope-wide",
                "symbol": None,
                "description": f"Verify mitigation for: {b['title']}.",
                "expected": b["mitigation"],
                "priority": "must" if b["severity"] == "high" else "should",
            }
        )
        idx += 1

    # Generate starter test file matched to target ecosystem.
    if target_key in {"fastapi", "django", "python"}:
        filename = "test_migration_validation.py"
        lines = [
            f'"""Starter migration validation tests ({primary_language} -> {target})."""',
            "import pytest",
            "",
        ]
        for c in cases[:8]:
            slug = c["id"].lower().replace("-", "_")
            sym = c["symbol"] or "target_module"
            lines.extend(
                [
                    f"def test_{slug}():",
                    f'    """[{c["category"]}] {c["file"]} ({sym}): {c["description"]}"""',
                    f'    # Expected: {c["expected"]}',
                    '    pytest.skip("Fill with baseline fixture assertion before cutover.")',
                    "",
                ]
            )
        starter_code = "\n".join(lines)
    elif target_key == "go":
        filename = "migration_validation_test.go"
        lines = [
            f"// Starter migration validation tests ({primary_language} -> {target}).",
            "package migrated",
            "",
            'import "testing"',
            "",
        ]
        for c in cases[:8]:
            fn_name = c["id"].replace("-", "")
            lines.extend(
                [
                    f"func Test{fn_name}(t *testing.T) {{",
                    f'\t// [{c["category"]}] {c["file"]}: {c["description"]}',
                    f'\t// Expected: {c["expected"]}',
                    '\tt.Skip("Fill with baseline golden-value assertion before cutover.")',
                    "}",
                    "",
                ]
            )
        starter_code = "\n".join(lines)
    elif target_key == "rust":
        filename = "migration_validation_test.rs"
        lines = [
            f"// Starter migration validation tests ({primary_language} -> {target}).",
            "",
        ]
        for c in cases[:8]:
            slug = c["id"].lower().replace("-", "_")
            lines.extend(
                [
                    "#[test]",
                    '#[ignore = "Fill with baseline golden-value assertion before cutover"]',
                    f"fn test_{slug}() {{",
                    f'    // [{c["category"]}] {c["file"]}: {c["description"]}',
                    f'    // Expected: {c["expected"]}',
                    "}",
                    "",
                ]
            )
        starter_code = "\n".join(lines)
    elif target_key in {"typescript", "fastify"}:
        filename = "migration_validation.test.ts"
        lines = [
            f"// Starter migration validation tests ({primary_language} -> {target}).",
            'import { describe, it } from "vitest";',
            "",
            f'describe("Migration Validation ({primary_language} -> {target})", () => {{',
        ]
        for c in cases[:8]:
            lines.extend(
                [
                    f'  it.skip("{c["id"]} [{c["category"]}] {c["file"]}", () => {{',
                    f'    // {c["description"]}',
                    f'    // Expected: {c["expected"]}',
                    "  });",
                ]
            )
        lines.append("});\n")
        starter_code = "\n".join(lines)
    else:
        filename = "MigrationValidationTests.cs" if "c#" in target_key else "migration_validation_checklist.md"
        if filename.endswith(".cs"):
            lines = [
                f"// Starter migration validation tests ({primary_language} -> {target}).",
                "using Xunit;",
                "",
                "public class MigrationValidationTests",
                "{",
            ]
            for c in cases[:8]:
                fn_name = c["id"].replace("-", "")
                lines.extend(
                    [
                        '    [Fact(Skip = "Fill with baseline golden-value assertion before cutover.")]',
                        f"    public void {fn_name}()",
                        "    {",
                        f'        // [{c["category"]}] {c["file"]}: {c["description"]}',
                        f'        // Expected: {c["expected"]}',
                        "    }",
                        "",
                    ]
                )
            lines.append("}\n")
            starter_code = "\n".join(lines)
        else:
            lines = [f"# Migration Validation Checklist ({primary_language} → {target})", ""]
            for c in cases:
                lines.append(f"- [ ] **{c['id']} ({c['category']})** — `{c['file']}`: {c['description']} *(Expected: {c['expected']})*")
            starter_code = "\n".join(lines) + "\n"

    return cases, filename, starter_code


def _render_markdown_plan(
    repo_source: str,
    primary_language: str,
    target: str,
    frameworks: list[str],
    selected_paths: list[str],
    compat_score: float,
    blockers: list[dict[str, Any]],
    dep_mappings: list[dict[str, Any]],
    phases: list[dict[str, Any]],
    validation_cases: list[dict[str, Any]],
    roi: dict[str, Any],
    verification_note: str,
) -> str:
    fw_text = ", ".join(frameworks) if frameworks else "None detected"
    lines = [
        f"# MigraForge Migration Plan: {primary_language} → {target}",
        "",
        f"- **Repository:** `{repo_source}`",
        f"- **Detected Stack:** {primary_language} (Frameworks: {fw_text})",
        f"- **Scope:** {len(selected_paths)} file(s)",
        f"- **Compatibility Score:** {compat_score:.0f} / 100 *(estimated from static signals)*",
        f"- **Effort Estimate:** {roi['hours_min']}–{roi['hours_max']} dev hours (~{roi['days_min']}–{roi['days_max']} dev days)",
        f"- **Recommendation:** **{roi['headline']}**",
        f"- **Verification Mode:** {verification_note}",
        "",
        "> **Honesty Note:** Scores and effort ranges are static estimates derived from repository signals, not measured runtime benchmarks.",
        "",
        "## Compatibility Issues & Blockers",
        "",
    ]
    if not blockers:
        lines.append("- No major platform or target-mismatch blockers detected statically.")
    else:
        for b in blockers:
            f_list = f" ({', '.join(f'`{p}`' for p in b['files'][:4])})" if b["files"] else ""
            lines.append(f"- **[{b['severity'].upper()}] {b['title']}**{f_list} — {b['detail']} *Mitigation:* {b['mitigation']}")

    lines.extend(["", "## Dependency & API Mappings", "", "| Source | Target Replacement | Effort | Status | Note |", "| --- | --- | --- | --- | --- |"])
    for m in dep_mappings:
        lines.append(f"| `{m['source_dependency']}` | {m['replacement']} | {m['effort']} | {m['status']} | {m['note']} |")

    lines.extend(["", "## Phased Migration Roadmap", ""])
    for ph in phases:
        lines.append(f"### Phase {ph['phase']}: {ph['title']} *(Risk: {ph['risk']} · {ph['hours_min']}–{ph['hours_max']} hrs)*")
        lines.append(ph["rationale"])
        if ph["files"]:
            lines.append("- **Files:** " + ", ".join(f"`{f}`" for f in ph["files"]))
        for task in ph["tasks"]:
            lines.append(f"- [ ] {task}")
        lines.append(f"- **Rollback:** {ph['rollback']}")
        lines.append("")

    lines.extend(["## Validation Test Plan", ""])
    for c in validation_cases:
        lines.append(f"- [ ] **{c['id']} [{c['category']}]** `{c['file']}` — {c['description']} *(Expected: {c['expected']})*")

    lines.extend(["", "## ROI Summary", "", roi["explanation"], ""])
    return "\n".join(lines)


def _optional_llm_summary(
    primary_language: str,
    target: str,
    frameworks: list[str],
    blockers: list[dict[str, Any]],
    compat_score: float,
    hours_range: tuple[int, int],
) -> str | None:
    """Optional Gemini summary enhancement when GEMINI_API_KEY is configured."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("MIGRAFORGE_LLM_KEY")
    if not api_key:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = (
        f"You are a senior software migration architect. Write a crisp 2-sentence executive summary "
        f"for migrating from {primary_language} (frameworks: {frameworks}) to {target}. "
        f"Static compatibility score: {compat_score:.0f}/100, estimated effort: {hours_range[0]}-{hours_range[1]} hrs, "
        f"key blockers: {[b['title'] for b in blockers]}. Do not invent measured runtime benchmarks."
    )
    try:
        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            params={"key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=10.0,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        return (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
            .strip()
            or None
        )
    except (httpx.HTTPError, ValueError, KeyError, IndexError):
        return None


def build_intelligence_report(
    analysis: dict[str, Any],
    selected_paths: list[str],
    target: str,
    *,
    priority_preset: PriorityPreset = "balanced",
    cost_assumptions: CostAssumptions | None = None,
) -> dict[str, Any]:
    """Produce a complete multi-language Migration Intelligence report from M1 RepositoryAnalysis."""
    all_files: list[dict[str, Any]] = analysis.get("files") or []
    edges: list[dict[str, Any]] = (analysis.get("dependency_graph") or {}).get("edges") or []
    primary_language: str = analysis.get("primary_language") or "Unknown"
    frameworks: list[str] = analysis.get("frameworks") or []
    role: str = analysis.get("role") or "library_or_cli"
    repo_flags: list[str] = analysis.get("platform_flags") or []
    repo_source: str = analysis.get("source") or "local_repository"

    file_map = {f["path"]: f for f in all_files}
    chosen_paths = [p for p in selected_paths if p in file_map]
    if not chosen_paths:
        chosen_paths = [
            f["path"]
            for f in all_files
            if f.get("language") not in {"Other", "Markdown", "JSON", "YAML", "TOML", "XML", "Solution"}
        ] or [f["path"] for f in all_files]
    selected_files = [file_map[p] for p in chosen_paths]

    scope_flags = sorted({fl for f in selected_files for fl in (f.get("platform_flags") or [])})
    if not scope_flags:
        scope_flags = repo_flags
    scope_deps = sorted({d for f in selected_files for d in (f.get("external_dependencies") or [])})
    if not scope_deps and len(chosen_paths) >= max(1, len(all_files) // 2):
        scope_deps = sorted(analysis.get("external_dependencies") or [])
    has_existing_tests = any(_is_test_path(f["path"]) for f in all_files)

    target_recs = recommend_targets(primary_language, frameworks, role, scope_flags)
    target_key = _match_target_key(target)
    matched_rec = next((r for r in target_recs if _match_target_key(r["id"]) == target_key), None)

    verification_mode, verification_note = determine_verification_mode(
        primary_language, chosen_paths, target, scope_flags
    )

    dep_mappings = _build_dependency_mappings(scope_deps, primary_language, target_key, scope_flags)
    blockers = _detect_blockers(selected_files, target, target_key, dep_mappings, target_recs)
    phases = _build_phased_plan(selected_files, edges, primary_language, target, blockers, has_existing_tests)
    validation_cases, test_filename, starter_test_code = _build_validation_suite(
        selected_files, primary_language, target, target_key, blockers
    )

    # Compute transparent static compatibility score (0–100).
    high_b = sum(1 for b in blockers if b["severity"] == "high")
    med_b = sum(1 for b in blockers if b["severity"] == "medium")
    mapped_count = sum(1 for m in dep_mappings if m["status"] in {"mapped", "compatible"})
    dep_ratio = (mapped_count / len(dep_mappings)) if dep_mappings else 0.85
    fit_bonus = {"best": 12.0, "good": 4.0, "moderate": -4.0, "poor": -26.0}.get(
        matched_rec["fit"] if matched_rec else "moderate", 0.0
    )
    compat_score = round(max(10.0, min(98.0, 72.0 * dep_ratio + 20.0 + fit_bonus - high_b * 12.0 - med_b * 5.0)), 1)
    compat_rating = "high" if compat_score >= 72 else ("medium" if compat_score >= 48 else "low")

    # Estimate effort & honest ROI scores.
    hours_min = sum(p["hours_min"] for p in phases)
    hours_max = sum(p["hours_max"] for p in phases)
    days_min = max(1, round(hours_min / 6.0))
    days_max = max(days_min, round(hours_max / 6.0))
    avg_hours = (hours_min + hours_max) / 2.0

    perf_tier = matched_rec["perf_gain"] if matched_rec else "Uncertain (custom target)"
    maint_tier = matched_rec["maintainability_gain"] if matched_rec else "Uncertain"
    port_tier = matched_rec["portability_gain"] if matched_rec else "Uncertain"

    def _tier_score(label: str) -> float:
        low = label.lower()
        if low.startswith("high"):
            return 90.0
        if "moderate–high" in low:
            return 80.0
        if "moderate" in low:
            return 68.0
        if "low–moderate" in low:
            return 55.0
        if low.startswith("low"):
            return 40.0
        return 50.0

    weights = ROIPriorities.from_preset(priority_preset).normalized()
    effort_score = max(15.0, min(95.0, 100.0 - (avg_hours * 1.1)))
    risk_score = max(10.0, min(95.0, 92.0 - high_b * 22.0 - med_b * 10.0))
    dep_score = round(dep_ratio * 100.0, 1)
    perf_score = _tier_score(perf_tier)
    qual_score = _tier_score(maint_tier)
    res_score = round((perf_score + _tier_score(port_tier)) / 2.0, 1)

    est_cost_usd: float | None = None
    payback_months: float | None = None
    if cost_assumptions and cost_assumptions.monthly_infra_cost_usd is not None:
        est_cost_usd = round(avg_hours * cost_assumptions.engineering_hourly_rate_usd, 2)
        comp_infra = cost_assumptions.monthly_infra_cost_usd * cost_assumptions.migrated_component_infra_share
        est_savings_frac = 0.35 if perf_score >= 85 else (0.20 if perf_score >= 65 else 0.08)
        monthly_savings = comp_infra * est_savings_frac
        payback_months = round(est_cost_usd / monthly_savings, 1) if monthly_savings > 0 else None
        fin_score = 90.0 if (payback_months and payback_months <= 6) else (70.0 if (payback_months and payback_months <= 12) else 40.0)
    else:
        fin_score = 50.0

    cat_scores = {
        "performance": round(perf_score, 1),
        "resources": round(res_score, 1),
        "code_quality": round(qual_score, 1),
        "dependencies": dep_score,
        "effort": round(effort_score, 1),
        "risk": round(risk_score, 1),
        "financial": round(fin_score, 1),
    }
    target_roi = round(sum(cat_scores[k] * weights[k] for k in weights), 1)
    keep_current_score = round(
        (45.0 * weights["performance"])
        + (50.0 * weights["resources"])
        + (72.0 * weights["code_quality"])
        + (100.0 * weights["dependencies"])
        + (100.0 * weights["effort"])
        + (94.0 * weights["risk"])
        + (55.0 * weights["financial"]),
        1,
    )

    recommend_keep = (
        (matched_rec and matched_rec["fit"] == "poor")
        or compat_score < 42
        or (keep_current_score - target_roi) >= 5.0
    )

    if recommend_keep:
        best_alt = next((r["label"] for r in target_recs if r["fit"] in {"best", "good"}), None)
        headline = f"Keep {primary_language} for now (or consider {best_alt})" if best_alt and matched_rec and matched_rec["fit"] == "poor" else f"Keep {primary_language} for now — migration risk/effort outweighs gains"
        explanation = (
            f"Under '{priority_preset}' priorities, migrating {len(chosen_paths)} file(s) to {target} "
            f"scored {target_roi}/100 vs keeping {primary_language} at {keep_current_score}/100 "
            f"({high_b} high-severity blocker(s), estimated {hours_min}–{hours_max} hrs)."
        )
    else:
        headline = f"Proceed gradually with {primary_language} → {target} ({days_min}–{days_max} dev days est.)"
        explanation = (
            f"{target} scored {target_roi}/100 vs keeping {primary_language} at {keep_current_score}/100 "
            f"under '{priority_preset}' priorities, with {compat_score:.0f}/100 static compatibility. "
            f"Start with Phase 1 leaf modules and validate parity before adapting UI/API boundaries."
        )

    ai_note = _optional_llm_summary(primary_language, target, frameworks, blockers, compat_score, (hours_min, hours_max))
    if ai_note:
        explanation = f"{ai_note} {explanation}"

    roi_estimate = {
        "data_origin": "estimated_from_static_signals",
        "priority_preset": priority_preset,
        "recommend_keep_current": recommend_keep,
        "headline": headline,
        "explanation": explanation,
        "target_roi_score": target_roi,
        "keep_current_score": keep_current_score,
        "category_scores": cat_scores,
        "hours_min": hours_min,
        "hours_max": hours_max,
        "days_min": days_min,
        "days_max": days_max,
        "directional_impact": {
            "performance": perf_tier,
            "maintainability": maint_tier,
            "portability": port_tier,
        },
        "estimated_migration_cost_usd": est_cost_usd,
        "estimated_payback_months": payback_months,
        "llm_enhanced": bool(ai_note),
        "disclaimer": (
            "Static intelligence estimate derived from repo structure, dependencies, and platform flags — "
            "NOT measured runtime benchmarks."
        ),
    }

    total_loc = sum(f.get("line_count", 0) for f in selected_files)
    markdown_plan = _render_markdown_plan(
        repo_source=repo_source,
        primary_language=primary_language,
        target=target,
        frameworks=frameworks,
        selected_paths=chosen_paths,
        compat_score=compat_score,
        blockers=blockers,
        dep_mappings=dep_mappings,
        phases=phases,
        validation_cases=validation_cases,
        roi=roi_estimate,
        verification_note=verification_note,
    )

    return {
        "data_origin": "estimated_from_static_signals",
        "source_language": primary_language,
        "target": target,
        "frameworks": frameworks,
        "role": role,
        "selected_paths": chosen_paths,
        "total_loc": total_loc,
        "has_existing_tests": has_existing_tests,
        "target_fit": matched_rec["fit"] if matched_rec else "moderate",
        "target_recommendations": target_recs,
        "verification_mode": verification_mode,
        "verification_note": verification_note,
        "compatibility_score": compat_score,
        "compatibility_rating": compat_rating,
        "blockers": blockers,
        "dependency_mappings": dep_mappings,
        "phases": phases,
        "markdown_plan": markdown_plan,
        "validation_cases": validation_cases,
        "starter_test_file": {
            "filename": test_filename,
            "content": starter_test_code,
        },
        "roi_estimate": roi_estimate,
    }
