"""MigraForge Member 3 handoff API (TEAM_HANDOFF.md integration contract)."""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from .build_manager import BuildManager
from .candidate_generator import go_main, rust_main, write_candidate
from .code_migrator import CodeMigrator
from .config import Settings, get_settings
from .context_builder import ContextBuilder
from .exporter import Exporter
from .handoff_engine import HandoffEngine
from .handoff_schemas import (
    ExperimentAccepted,
    ExperimentRequest,
    RunnerRequest,
    RunnerResponse,
    StoredRunResult,
    SuiteDefinition,
)
from .handoff_store import HandoffStore
from .interoperability import generate_interop
from .llm.client import LLMClient
from .sandbox import WorkspaceManager
from .shared.schemas import ExperimentConfig, FileRole, GeneratedFile, ScopeItem, ScopeKind, TargetSpec
from .suite_executor import FIXTURES_DIR, SCORE_REPO, CompatibilityRunner, load_suite, register_suite


class PrototypeFileInput(BaseModel):
    path: str
    content: str


class PrototypeRequest(BaseModel):
    target: Literal["rust", "go"]
    files: list[PrototypeFileInput] = Field(..., min_length=1, max_length=3)
    dependency_mapping: dict[str, str] = Field(default_factory=dict)
    deterministic: bool = True
    sample_id: str | None = None
    guard_lengths: bool = False


_PROTO_ID_RE = re.compile(r"^proto-[a-f0-9]{10}$")


def _file_role_for_path(path: str) -> FileRole:
    lower = path.lower()
    if lower.endswith(("cargo.toml", "go.mod", "go.sum")):
        return FileRole.CONFIG
    if "interop_bridge" in lower:
        return FileRole.INTEROP
    return FileRole.MIGRATED


def _lang_for_path(path: str, fallback: str) -> str:
    if path.endswith(".rs"):
        return "rust"
    if path.endswith(".go"):
        return "go"
    if path.endswith(".py"):
        return "python"
    if path.endswith(".toml"):
        return "toml"
    if path.endswith((".mod", ".sum")):
        return "go"
    return fallback


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    if settings is None and "DATABASE_URL" not in os.environ:
        db_target: Path | str = Path("migration_runs.db")
    else:
        db_target = Path(cfg.database_url.replace("sqlite:///", "")) if cfg.database_url.startswith("sqlite:///") else ":memory:"
    store = HandoffStore(db_target)
    engine = HandoffEngine(store, cfg)
    runner = CompatibilityRunner(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        engine._executor.shutdown(wait=False)

    app = FastAPI(title="MigraForge M3 · Migration Experiment Engine", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = cfg
    app.state.store = store
    app.state.engine = engine
    app.state.runner = runner

    @app.api_route("/", methods=["GET", "HEAD"])
    def root() -> dict[str, str]:
        return {"status": "ok", "member": "M3", "docs": "/docs"}

    @app.api_route("/health", methods=["GET", "HEAD"])
    def health() -> dict[str, str]:
        return {"status": "ok", "member": "M3", "sandbox_backend": cfg.sandbox_backend}

    @app.get("/runner/suites/{suite_id}", response_model=SuiteDefinition)
    def get_suite(suite_id: str) -> SuiteDefinition:
        try:
            return load_suite(suite_id, artifacts_dir=cfg.artifacts_dir)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/runner/suites", response_model=SuiteDefinition, status_code=201)
    def create_suite(suite: SuiteDefinition) -> SuiteDefinition:
        if (FIXTURES_DIR / f"{suite.suite_id.replace('-', '_')}.json").is_file():
            raise HTTPException(status_code=409, detail=f"built-in fixture suite cannot be overridden: {suite.suite_id}")
        register_suite(suite, cfg.artifacts_dir)
        return suite

    @app.post("/runner/compatibility", response_model=RunnerResponse)
    def run_compatibility(request: RunnerRequest) -> RunnerResponse:
        try:
            return runner.run(request)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/experiments", response_model=ExperimentAccepted)
    def create_experiment(request: ExperimentRequest) -> ExperimentAccepted:
        if store.get_status(request.run_id) is not None and request.run_id:
            raise HTTPException(status_code=409, detail=f"run_id already exists: {request.run_id}")
        return engine.start(request)

    @app.get("/experiments/{run_id}", response_model=StoredRunResult)
    def get_experiment(run_id: str) -> StoredRunResult:
        result = store.get_result(run_id)
        if result is None:
            raise HTTPException(status_code=404, detail=f"run not found or still running: {run_id}")
        return result

    @app.get("/experiments/{run_id}/detail")
    def get_experiment_detail(run_id: str) -> dict:
        detail = store.get_detail(run_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"run not found or still running: {run_id}")
        return detail

    @app.get("/experiments/{run_id}/events")
    def stream_events(run_id: str):
        if store.get_status(run_id) is None:
            raise HTTPException(status_code=404, detail=f"run not found: {run_id}")

        def gen():
            cursor = 0
            import time

            while True:
                events = store.get_events(run_id, after_id=cursor)
                for eid, event in events:
                    cursor = eid
                    yield f"data: {event.model_dump_json()}\n\n"
                status = store.get_status(run_id)
                if status in {"completed", "failed"} and not store.get_events(run_id, after_id=cursor):
                    break
                time.sleep(0.15)

        return StreamingResponse(gen(), media_type="text/event-stream")

    @app.get("/experiments/{run_id}/export")
    def export_run(run_id: str):
        zip_path = (cfg.artifacts_dir.resolve() / run_id / "export.zip")
        if not zip_path.is_file():
            raise HTTPException(status_code=404, detail=f"export not ready: {run_id}")
        return FileResponse(zip_path, media_type="application/zip", filename=f"{run_id}.zip")

    @app.get("/runs")
    def list_runs() -> list[dict]:
        return store.list_runs()

    @app.get("/samples")
    def list_samples() -> list[dict]:
        """Built-in Python samples backed by real M3 fixtures for zero-Docker Lab previews."""
        samples: list[dict] = []
        calc_path = SCORE_REPO / "calc.py"
        if calc_path.is_file():
            samples.append(
                {
                    "id": "calc-pure-python",
                    "title": "calc.py (Pure Numeric)",
                    "description": "AST-translatable fib, add, and factorial via M3 CodeMigrator + interop bridge.",
                    "suite_id": None,
                    "supports_repair_preview": False,
                    "default_dependency_mapping": {},
                    "files": [{"path": "calc.py", "content": calc_path.read_text(encoding="utf-8")}],
                }
            )
        scores_path = SCORE_REPO / "scores.py"
        if scores_path.is_file():
            samples.append(
                {
                    "id": "dot-v1-numpy",
                    "title": "scores.py (numpy.dot · dot-v1)",
                    "description": "NumPy dot-product kernel mapped to ndarray (Rust) or gonum (Go), with bounded length-guard repair preview.",
                    "suite_id": "dot-v1",
                    "supports_repair_preview": True,
                    "default_dependency_mapping": {"numpy": "ndarray / gonum.org/v1/gonum"},
                    "files": [{"path": "scores.py", "content": scores_path.read_text(encoding="utf-8")}],
                }
            )
        return samples

    @app.get("/prototype/{proto_id}/export")
    def export_prototype(proto_id: str):
        if not _PROTO_ID_RE.match(proto_id):
            raise HTTPException(status_code=400, detail="Invalid prototype ID")
        export_root = (cfg.artifacts_dir.resolve() / proto_id).resolve()
        if cfg.artifacts_dir.resolve() not in export_root.parents or not export_root.is_dir():
            raise HTTPException(status_code=404, detail=f"prototype export not found: {proto_id}")
        zip_path = export_root / "export.zip"
        if not zip_path.is_file():
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for path in sorted(export_root.rglob("*")):
                    if path.is_file() and path != zip_path:
                        archive.write(path, path.relative_to(export_root))
        return FileResponse(zip_path, media_type="application/zip", filename=f"{proto_id}.zip")

    @app.post("/prototype/generate")
    def generate_prototype(request: PrototypeRequest) -> dict:
        """Zero-Docker prototype generation using M3's core engine (CodeMigrator, interop, WorkspaceManager, Exporter)."""
        proto_id = f"proto-{uuid.uuid4().hex[:10]}"
        ws_mgr = WorkspaceManager(cfg)
        warnings: list[str] = []
        workspace: Path | None = None
        repair_preview: dict | None = None
        suite_preview: dict | None = None
        try:
            with tempfile.TemporaryDirectory(prefix="mf_proto_src_") as tmp_src:
                src_root = Path(tmp_src)
                scope_items: list[ScopeItem] = []
                for item in request.files:
                    rel = Path(item.path.replace("\\", "/"))
                    if rel.is_absolute() or ".." in rel.parts:
                        raise HTTPException(status_code=400, detail=f"Unsafe file path: {item.path}")
                    dest = src_root / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(item.content, encoding="utf-8")
                    scope_items.append(ScopeItem(path=rel.as_posix(), kind=ScopeKind.FILE))

                workspace = ws_mgr.create(proto_id, request.target, str(src_root))
                is_dot_sample = request.sample_id == "dot-v1-numpy" or (
                    len(request.files) == 1
                    and "def score(" in request.files[0].content
                    and ("np.dot" in request.files[0].content or "numpy.dot" in request.files[0].content)
                )

                if is_dot_sample:
                    suite = load_suite("dot-v1")
                    pkg = (
                        "ndarray"
                        if request.target == "rust"
                        else "gonum.org/v1/gonum"
                    )
                    written = write_candidate(
                        workspace,
                        request.target,
                        pkg,
                        guard_lengths=request.guard_lengths,
                        suite=suite,
                    )
                    generated = [
                        GeneratedFile(
                            path=p.relative_to(workspace).as_posix(),
                            language=_lang_for_path(p.name, request.target),
                            role=_file_role_for_path(p.name),
                            content=p.read_text(encoding="utf-8"),
                        )
                        for p in written
                    ]
                    mode = "dot_v1_candidate"
                    interop_strategy = "subprocess"
                    main_path = "src/main.rs" if request.target == "rust" else "main.go"
                    unguarded = rust_main(False) if request.target == "rust" else go_main(False)
                    guarded = rust_main(True) if request.target == "rust" else go_main(True)
                    repair_preview = {
                        "target_file": main_path,
                        "issue": "unequal_lengths causes panic/abort in ndarray.dot or gonum/floats.Dot; Python raises ValueError('length_mismatch: ...').",
                        "guard_applied": request.guard_lengths,
                        "attempt_0_code": unguarded,
                        "attempt_1_code": guarded,
                        "resolution": "Adds explicit length check before dot product and emits JSON {\"error\": \"length_mismatch: ...\"} matching Python baseline.",
                    }
                    suite_preview = suite.model_dump(mode="json")
                    warnings.append(
                        "Preview only (no Docker execution): run Optional Docker Verification to compile and verify parity."
                    )
                else:
                    target_spec = TargetSpec(language=request.target)
                    exp_cfg = ExperimentConfig(
                        experiment_id=proto_id,
                        repository_ref=str(src_root),
                        source_language="python",
                        scope=scope_items,
                        targets=[target_spec],
                        dependency_mapping={request.target: dict(request.dependency_mapping)},
                    )
                    ctx = ContextBuilder().build(exp_cfg, target_spec, workspace=src_root)
                    llm = LLMClient(cfg)
                    use_det = request.deterministic or cfg.mock_llm
                    try:
                        generated = CodeMigrator(llm).generate(ctx, deterministic=use_det)
                        mode = "deterministic" if use_det else "llm"
                    except Exception as exc:
                        warnings.append(
                            f"Deterministic translator fallback used ({type(exc).__name__}: {exc})."
                        )
                        generated = CodeMigrator(llm).generate(ctx, deterministic=True)
                        mode = "deterministic_fallback"

                    interop = generate_interop(ctx, generated, offline=True)
                    interop_strategy = interop.strategy
                    generated.extend(interop.files)
                    deps = BuildManager().dependency_configs(
                        request.target, dict(request.dependency_mapping), generated
                    )
                    generated.extend(deps)
                    BuildManager().write_generated_files(workspace, generated)

                git_patch = ws_mgr.git_diff(workspace)
                Exporter(cfg.artifacts_dir).export(
                    experiment_id=proto_id,
                    target=request.target,
                    generated_files=generated,
                    git_patch=git_patch,
                    build_log=f"[prototype:{mode}] generated without Docker execution",
                    validation=None,
                    benchmarks=None,
                    tests=[],
                )
                return {
                    "prototype_id": proto_id,
                    "target": request.target,
                    "mode": mode,
                    "interop_strategy": interop_strategy,
                    "generated_files": [f.model_dump(mode="json") for f in generated],
                    "git_patch": git_patch,
                    "artifact_zip_url": f"/prototype/{proto_id}/export",
                    "repair_preview": repair_preview,
                    "suite_preview": suite_preview,
                    "warnings": warnings,
                }
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc
        finally:
            if workspace is not None:
                ws_mgr.cleanup_target(proto_id, request.target)

    return app


app = create_app()
