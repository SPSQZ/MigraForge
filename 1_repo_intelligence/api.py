from typing import Dict
import networkx as nx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from repository_intelligence.ast_parser import parse_python_file
from repository_intelligence.blast_radius import calculate_blast_radius
from repository_intelligence.dependency_graph import build_dependency_graph
from repository_intelligence.importer import import_repository
from repository_intelligence.scanner import scan_repository
from schemas import (
    BlastRadiusReport,
    FileAnalysis,
    MigrationScope,
    RepositoryAnalysis,
)

app = FastAPI(title="MigraForge - Member 1 Repository Intelligence", version="0.1.0")

_REPO_CACHE: Dict[str, tuple[RepositoryAnalysis, nx.DiGraph]] = {}


class AnalyzeRequest(BaseModel):
    source: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/repo/analyze", response_model=RepositoryAnalysis)
def analyze_repository(req: AnalyzeRequest):
    try:
        repo_id, root = import_repository(req.source)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    raw_files, lang_counts = scan_repository(root)
    analyzed_files = []
    all_ext_deps = set()

    for meta in raw_files:
        if meta["language"] == "Python":
            fa = parse_python_file(meta)
        else:
            fa = FileAnalysis(
                path=meta["path"],
                language=meta["language"],
                size_bytes=meta["size_bytes"],
                line_count=meta["line_count"],
            )
        analyzed_files.append(fa)
        all_ext_deps.update(fa.external_dependencies)

    nx_graph, dep_graph = build_dependency_graph(analyzed_files)

    analysis = RepositoryAnalysis(
        repo_id=repo_id,
        source=req.source,
        total_files=len(analyzed_files),
        languages=lang_counts,
        files=analyzed_files,
        external_dependencies=sorted(all_ext_deps),
        dependency_graph=dep_graph,
    )
    _REPO_CACHE[repo_id] = (analysis, nx_graph)
    return analysis


@app.post("/repo/blast-radius", response_model=BlastRadiusReport)
def get_blast_radius(scope: MigrationScope):
    if scope.repo_id not in _REPO_CACHE:
        raise HTTPException(status_code=404, detail="Repository not found. Run /repo/analyze first.")
    analysis, nx_graph = _REPO_CACHE[scope.repo_id]
    return calculate_blast_radius(
        repo_id=scope.repo_id,
        selected_paths=scope.selected_paths,
        graph=nx_graph,
        files=analysis.files,
    )
