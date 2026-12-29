from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Dict

import networkx as nx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from repository_intelligence.ast_parser import parse_python_file
from repository_intelligence.blast_radius import calculate_blast_radius
from repository_intelligence.dependency_graph import build_dependency_graph
from repository_intelligence.importer import import_repository
from repository_intelligence.multi_lang import (
    infer_repo_profile,
    parse_manifests,
    parse_multilang_file,
)
from repository_intelligence.scanner import scan_repository
from schemas import (
    BlastRadiusReport,
    FileAnalysis,
    MigrationScope,
    RepositoryAnalysis,
    RepositoryCreateRequest,
    RepositoryCreateResponse,
    ScopeCreateRequest,
    ScopeFile,
    ScopeResponse,
)

app = FastAPI(title="MigraForge - Member 1 Repository Intelligence", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# repo_id -> (analysis, nx_graph, root_path, revision)
_REPO_CACHE: Dict[str, tuple[RepositoryAnalysis, nx.DiGraph, Path, str]] = {}
_SCOPE_CACHE: Dict[str, ScopeResponse] = {}

_MULTILANG_PARSED = {"C#", "C", "C++", "Go", "Rust", "JavaScript", "TypeScript", "Java", "Kotlin", "XAML"}


class AnalyzeRequest(BaseModel):
    source: str


def _get_revision(root: Path, repo_id: str) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return f"local-{repo_id}"


def _is_test_file(rel_path: str) -> bool:
    name = Path(rel_path).name.lower()
    parts = [p.lower() for p in Path(rel_path).parts]
    return (
        name.startswith("test_")
        or name.endswith(("_test.py", "_test.go", ".test.ts", ".test.js", ".spec.ts", ".spec.js", "tests.cs", "test.cs", "test.java"))
        or any(p in {"tests", "test", "__tests__"} or p.endswith(".tests") for p in parts)
        or name == "conftest.py"
    )


def _clean_rel_path(raw: str) -> str:
    rel_path = raw.replace("\\", "/")
    while rel_path.startswith("./"):
        rel_path = rel_path[2:]
    return rel_path


def _analyze_and_cache(source: str) -> tuple[RepositoryAnalysis, nx.DiGraph, Path, str]:
    repo_id, root = import_repository(source)
    raw_files, lang_counts = scan_repository(root)
    manifests = parse_manifests(raw_files)
    analyzed_files = []

    for meta in raw_files:
        if meta["language"] == "Python":
            fa = parse_python_file(meta)
        elif meta["language"] in _MULTILANG_PARSED:
            fa = parse_multilang_file(meta)
        else:
            fa = FileAnalysis(
                path=meta["path"],
                language=meta["language"],
                size_bytes=meta["size_bytes"],
                line_count=meta["line_count"],
            )
        analyzed_files.append(fa)

    # build_dependency_graph resolves multi-language edges and prunes local sibling roots.
    nx_graph, dep_graph = build_dependency_graph(analyzed_files, root=root)
    primary_lang, frameworks, role, platform_flags = infer_repo_profile(analyzed_files, manifests)

    all_ext_deps = sorted(
        {dep for fa in analyzed_files for dep in fa.external_dependencies}
        | {dep for m in manifests for dep in m.dependencies}
    )

    analysis = RepositoryAnalysis(
        repo_id=repo_id,
        source=source,
        total_files=len(analyzed_files),
        languages=lang_counts,
        files=analyzed_files,
        external_dependencies=all_ext_deps,
        dependency_graph=dep_graph,
        primary_language=primary_lang,
        frameworks=frameworks,
        role=role,
        manifests=manifests,
        platform_flags=platform_flags,
    )
    revision = _get_revision(root, repo_id)
    _REPO_CACHE[repo_id] = (analysis, nx_graph, root, revision)
    return analysis, nx_graph, root, revision


def _resolve_callers_and_tests(
    symbol: str | None,
    blast: BlastRadiusReport,
    file_map: Dict[str, FileAnalysis],
) -> tuple[list[str], list[str]]:
    dependents = sorted(set(blast.direct_dependents) | set(blast.indirect_dependents))
    affected_tests = [p for p in dependents if _is_test_file(p)]
    affected_callers: list[str] = []

    for dep_path in dependents:
        if _is_test_file(dep_path):
            continue
        fa = file_map.get(dep_path)
        if not fa:
            affected_callers.append(dep_path)
            continue
        matched: list[str] = []
        if symbol:
            for fn in fa.functions:
                if any(c == symbol or c.endswith(f".{symbol}") for c in fn.calls):
                    matched.append(f"{dep_path}:{fn.name}")
            for cls in fa.classes:
                for meth in cls.methods:
                    if any(c == symbol or c.endswith(f".{symbol}") for c in meth.calls):
                        matched.append(f"{dep_path}:{cls.name}.{meth.name}")
        if matched:
            affected_callers.extend(matched)
        else:
            affected_callers.append(dep_path)

    return sorted(set(affected_callers)), sorted(set(affected_tests))


@app.get("/health")
def health():
    return {"status": "ok", "member": "M1", "version": "0.2.0"}


@app.post("/repo/analyze", response_model=RepositoryAnalysis)
def analyze_repository(req: AnalyzeRequest):
    try:
        analysis, _graph, _root, _rev = _analyze_and_cache(req.source)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return analysis


@app.post("/repositories", response_model=RepositoryCreateResponse)
def create_repository(req: RepositoryCreateRequest):
    try:
        analysis, _graph, _root, revision = _analyze_and_cache(req.source)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RepositoryCreateResponse(
        repo_id=analysis.repo_id,
        revision=revision,
        source=analysis.source,
        total_files=analysis.total_files,
        languages=analysis.languages,
        external_dependencies=analysis.external_dependencies,
        analysis=analysis,
    )


@app.get("/repositories/{repo_id}", response_model=RepositoryAnalysis)
def get_repository(repo_id: str):
    entry = _REPO_CACHE.get(repo_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Repository not found. Run /repositories or /repo/analyze first.")
    return entry[0]


@app.post("/repo/blast-radius", response_model=BlastRadiusReport)
def get_blast_radius(scope: MigrationScope):
    if scope.repo_id not in _REPO_CACHE:
        raise HTTPException(status_code=404, detail="Repository not found. Run /repo/analyze first.")
    analysis, nx_graph, _root, _rev = _REPO_CACHE[scope.repo_id]
    return calculate_blast_radius(
        repo_id=scope.repo_id,
        selected_paths=[_clean_rel_path(p) for p in scope.selected_paths],
        graph=nx_graph,
        files=analysis.files,
    )


@app.post("/scopes", response_model=ScopeResponse)
def create_scope(req: ScopeCreateRequest):
    if req.repo_id and req.repo_id in _REPO_CACHE:
        analysis, nx_graph, root, revision = _REPO_CACHE[req.repo_id]
    elif req.source:
        try:
            analysis, nx_graph, root, revision = _analyze_and_cache(req.source)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        raise HTTPException(
            status_code=404 if req.repo_id else 400,
            detail="Provide a cached repo_id or a valid source directory/URL.",
        )

    raw_paths = list(req.paths) if req.paths else ([req.path] if req.path else [])
    if not raw_paths:
        raise HTTPException(status_code=400, detail="Provide 'path' or non-empty 'paths'.")

    selected_paths = list(dict.fromkeys(_clean_rel_path(p) for p in raw_paths))
    file_map = {f.path: f for f in analysis.files}

    scope_files: list[ScopeFile] = []
    combined_imports: set[str] = set()
    combined_deps: set[str] = set()
    combined_flags: set[str] = set()
    for rel_path in selected_paths:
        fa = file_map.get(rel_path)
        if fa is None:
            raise HTTPException(status_code=404, detail=f"File not found in repository: {rel_path}")
        abs_file = root / rel_path
        if not abs_file.is_file():
            raise HTTPException(status_code=404, detail=f"File missing on disk: {rel_path}")
        content = abs_file.read_text(encoding="utf-8", errors="ignore")
        scope_files.append(ScopeFile(path=rel_path, content=content))
        combined_imports.update(fa.external_dependencies or fa.imports)
        combined_deps.update(fa.external_dependencies)
        combined_flags.update(fa.platform_flags)

    primary_path = selected_paths[0]
    primary_fa = file_map[primary_path]
    signature: str | None = None
    line_start: int | None = None
    line_end: int | None = None

    if len(selected_paths) == 1 and req.symbol:
        for fn in primary_fa.functions:
            if fn.name == req.symbol:
                ret = f" -> {fn.returns}" if fn.returns else ""
                signature = f"{fn.name}({', '.join(fn.args)}){ret}"
                line_start = fn.start_line
                line_end = fn.end_line
                break
        if signature is None:
            for cls in primary_fa.classes:
                if cls.name == req.symbol:
                    bases = f"({', '.join(cls.bases)})" if cls.bases else ""
                    signature = f"class {cls.name}{bases}"
                    line_start = cls.start_line
                    line_end = cls.end_line
                    break
        if signature is None:
            raise HTTPException(status_code=404, detail=f"Symbol '{req.symbol}' not found in {primary_path}")

    blast = calculate_blast_radius(
        repo_id=analysis.repo_id,
        selected_paths=selected_paths,
        graph=nx_graph,
        files=analysis.files,
    )
    affected_callers, affected_tests = _resolve_callers_and_tests(
        req.symbol if len(selected_paths) == 1 else None,
        blast,
        file_map,
    )

    if req.scope_id:
        scope_id = req.scope_id
    else:
        key = f"{analysis.repo_id}:{revision}:{','.join(selected_paths)}:{req.symbol or ''}"
        scope_id = f"scope-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:10]}"

    combined_source = (
        scope_files[0].content
        if len(scope_files) == 1
        else "\n\n".join(f"// --- {sf.path} ---\n{sf.content}" for sf in scope_files)
    )

    scope_obj = ScopeResponse(
        scope_id=scope_id,
        repo_id=analysis.repo_id,
        revision=revision,
        path=primary_path,
        selected_paths=selected_paths,
        symbol=req.symbol if len(selected_paths) == 1 else None,
        signature=signature,
        line_start=line_start,
        line_end=line_end,
        source_code=combined_source,
        imports=sorted(combined_deps or combined_imports),
        extracted_dependencies=sorted(combined_deps),
        affected_callers=affected_callers,
        affected_tests=affected_tests,
        files=scope_files,
        primary_language=analysis.primary_language,
        frameworks=analysis.frameworks,
        role=analysis.role,
        platform_flags=sorted(combined_flags),
        blast_radius_risk=blast.risk_level.lower(),  # type: ignore[arg-type]
        blast_radius=blast,
    )
    _SCOPE_CACHE[scope_id] = scope_obj
    return scope_obj


@app.get("/scopes/{scope_id}", response_model=ScopeResponse)
def get_scope(scope_id: str):
    scope_obj = _SCOPE_CACHE.get(scope_id)
    if scope_obj is None:
        raise HTTPException(status_code=404, detail=f"Scope not found: {scope_id}")
    return scope_obj
