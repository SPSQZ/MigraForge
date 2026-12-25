"""MigraForge Member 3 handoff API (TEAM_HANDOFF.md integration contract)."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from .config import Settings, get_settings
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
from .suite_executor import CompatibilityRunner, load_suite


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    store = HandoffStore(Path(cfg.database_url.replace("sqlite:///", "")) if cfg.database_url.startswith("sqlite:///") else ":memory:")
    engine = HandoffEngine(store, cfg)
    runner = CompatibilityRunner(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        engine._executor.shutdown(wait=False)

    app = FastAPI(title="MigraForge M3 · Migration Experiment Engine", version="1.0.0", lifespan=lifespan)
    app.state.settings = cfg
    app.state.store = store
    app.state.engine = engine
    app.state.runner = runner

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "member": "M3", "sandbox_backend": cfg.sandbox_backend}

    @app.get("/runner/suites/{suite_id}", response_model=SuiteDefinition)
    def get_suite(suite_id: str) -> SuiteDefinition:
        try:
            return load_suite(suite_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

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

    return app


app = create_app()
