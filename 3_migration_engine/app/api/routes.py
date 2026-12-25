from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse

from ..config import Settings, get_settings
from ..database import ExperimentStore, utcnow
from ..shared.schemas import (
    BenchmarkMetrics,
    ExperimentConfig,
    ExperimentCreateResponse,
    ExperimentResult,
    ExperimentStatus,
    ExperimentStatusResponse,
    GeneratedFile,
    LogEntry,
    SSEEvent,
    ValidationResult,
)

router = APIRouter()

TERMINAL = {
    ExperimentStatus.COMPLETED,
    ExperimentStatus.FAILED,
    ExperimentStatus.CANCELLED,
}


def _store(request: Request) -> ExperimentStore:
    return request.app.state.store


def _settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", get_settings())


def _manager(request: Request) -> Any | None:
    return getattr(request.app.state, "manager", None)


def _mock_result(config: ExperimentConfig, target: str) -> ExperimentResult:
    now = utcnow()
    return ExperimentResult(
        experiment_id=config.experiment_id,
        target=target,
        status=ExperimentStatus.COMPLETED,
        progress=1.0,
        generated_files=[
            GeneratedFile(
                path=f"migrated/{config.experiment_id}_{target}.{'rs' if target == 'rust' else 'go'}",
                language=target,
                content="// mock migrated output",
            )
        ],
        validation=ValidationResult(
            target=target,
            build_success=True,
            build_log="[mock] build succeeded",
            tests_total=len(config.tests),
            tests_passed=len(config.tests),
            tests_failed=0,
            repair_attempts=0,
            final_status="passed",
        ),
        benchmarks=BenchmarkMetrics(
            target=target,
            execution_time_ms=1.0,
            cpu_time_ms=1.0,
            peak_memory_mb=1.0,
            startup_time_ms=1.0,
            iterations=config.constraints.benchmark_iterations,
            warmup_iterations=config.constraints.benchmark_warmup_iterations,
            measured_at=now,
            notes="synthetic mock-mode fixture, not a measured benchmark",
            synthetic=True,
        ),
        logs=[LogEntry(phase="mock", message="deterministic mock run", timestamp=now)],
        started_at=now,
        finished_at=now,
    )


def _mock_start(request: Request, config: ExperimentConfig) -> None:
    store = _store(request)
    for target in config.targets:
        lang = str(target.language)
        result = _mock_result(config, lang)
        store.save_result(result)
        for phase, status, progress, msg in [
            ("preparing", ExperimentStatus.PREPARING, 0.1, "mock workspace ready"),
            ("generating", ExperimentStatus.GENERATING, 0.3, "mock code generated"),
            ("building", ExperimentStatus.BUILDING, 0.5, "mock build succeeded"),
            ("validating", ExperimentStatus.VALIDATING, 0.7, "mock validation passed"),
            ("benchmarking", ExperimentStatus.BENCHMARKING, 0.9, "mock synthetic metrics"),
            ("completed", ExperimentStatus.COMPLETED, 1.0, "mock experiment complete"),
        ]:
            store.emit_event(
                SSEEvent(
                    experiment_id=config.experiment_id,
                    target=lang,
                    phase=phase,
                    status=status,
                    progress=progress,
                    message=msg,
                    timestamp=utcnow(),
                )
            )
    store.set_overall_status(config.experiment_id, ExperimentStatus.COMPLETED)


@router.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "migration-engine", "member": 3}


@router.post("/experiments", response_model=ExperimentCreateResponse)
def create_experiment(config: ExperimentConfig, request: Request) -> ExperimentCreateResponse:
    store = _store(request)
    if store.get_config(config.experiment_id) is not None:
        raise HTTPException(status_code=409, detail="experiment_id already exists")
    store.create_experiment(config)
    store.emit_event(
        SSEEvent(
            experiment_id=config.experiment_id,
            target="*",
            phase="created",
            status=ExperimentStatus.QUEUED,
            progress=0.0,
            message="experiment created",
            timestamp=utcnow(),
        )
    )
    return ExperimentCreateResponse(
        experiment_id=config.experiment_id,
        status=ExperimentStatus.QUEUED,
        targets=[str(t.language) for t in config.targets],
    )


@router.post("/experiments/{experiment_id}/start")
async def start_experiment(experiment_id: str, request: Request) -> dict[str, Any]:
    store = _store(request)
    config = store.get_config(experiment_id)
    if config is None:
        raise HTTPException(status_code=404, detail="experiment not found")
    manager = _manager(request)
    if manager is not None:
        await manager.start(config)
    elif _settings(request).mock_llm or _settings(request).mock_sandbox:
        _mock_start(request, config)
    else:
        raise HTTPException(status_code=503, detail="experiment manager not initialized")
    return {"experiment_id": experiment_id, "status": "accepted"}


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: str, request: Request) -> dict[str, Any]:
    store = _store(request)
    results = store.get_results(experiment_id)
    if not results:
        raise HTTPException(status_code=404, detail="experiment not found")
    return {
        "experiment_id": experiment_id,
        "overall_status": store.get_overall_status(experiment_id).value,
        "results": [r.model_dump(mode="json") for r in results],
    }


@router.get("/experiments/{experiment_id}/status", response_model=ExperimentStatusResponse)
def get_experiment_status(experiment_id: str, request: Request) -> ExperimentStatusResponse:
    store = _store(request)
    results = store.get_results(experiment_id)
    if not results:
        raise HTTPException(status_code=404, detail="experiment not found")
    return ExperimentStatusResponse(
        experiment_id=experiment_id,
        overall_status=store.get_overall_status(experiment_id),
        targets={r.target: r.status for r in results},
        progress=round(sum(r.progress for r in results) / len(results), 4),
    )


@router.get("/experiments/{experiment_id}/stream")
async def stream_experiment(
    experiment_id: str, request: Request, last_event_id: int = 0
) -> StreamingResponse:
    store = _store(request)
    if store.get_config(experiment_id) is None:
        raise HTTPException(status_code=404, detail="experiment not found")
    header_id = request.headers.get("last-event-id")
    cursor = max(last_event_id, int(header_id) if header_id and header_id.isdigit() else 0)

    async def gen() -> AsyncIterator[str]:
        nonlocal cursor
        idle = 0
        while True:
            if await request.is_disconnected():
                break
            events = store.get_events(experiment_id, after_id=cursor)
            for ev in events:
                cursor = max(cursor, store.last_event_id(experiment_id))
                data = json.dumps(ev.model_dump(mode="json"))
                yield f"id: {cursor}\nevent: status\ndata: {data}\n\n"
                idle = 0
            status = store.get_overall_status(experiment_id)
            if status in TERMINAL and not events:
                idle += 1
                if idle >= 2:
                    break
            else:
                idle = 0
            await asyncio.sleep(0.2)

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/experiments/{experiment_id}/cancel")
def cancel_experiment(experiment_id: str, request: Request) -> dict[str, Any]:
    store = _store(request)
    if not store.request_cancel(experiment_id):
        raise HTTPException(status_code=404, detail="experiment not found")
    manager = _manager(request)
    if manager is not None and hasattr(manager, "cancel"):
        manager.cancel(experiment_id)
    store.set_overall_status(experiment_id, ExperimentStatus.CANCELLED)
    store.emit_event(
        SSEEvent(
            experiment_id=experiment_id,
            target="*",
            phase="cancelled",
            status=ExperimentStatus.CANCELLED,
            progress=0.0,
            message="cancellation requested",
            timestamp=utcnow(),
        )
    )
    return {"experiment_id": experiment_id, "status": "cancelled"}


def _require_result(request: Request, experiment_id: str, target: str) -> ExperimentResult:
    result = _store(request).get_result(experiment_id, target)
    if result is None:
        raise HTTPException(status_code=404, detail=f"no result for target {target}")
    return result


@router.get("/experiments/{experiment_id}/targets/{target}/validation")
def get_validation(experiment_id: str, target: str, request: Request) -> dict[str, Any]:
    result = _require_result(request, experiment_id, target)
    return result.validation.model_dump(mode="json") if result.validation else {}


@router.get("/experiments/{experiment_id}/targets/{target}/benchmarks")
def get_benchmarks(experiment_id: str, target: str, request: Request) -> dict[str, Any]:
    result = _require_result(request, experiment_id, target)
    return result.benchmarks.model_dump(mode="json") if result.benchmarks else {}


@router.get("/experiments/{experiment_id}/targets/{target}/logs")
def get_logs(experiment_id: str, target: str, request: Request) -> list[dict[str, Any]]:
    return [e.model_dump(mode="json") for e in _require_result(request, experiment_id, target).logs]


@router.get("/experiments/{experiment_id}/artifacts")
def list_artifacts(experiment_id: str, request: Request) -> list[dict[str, Any]]:
    store = _store(request)
    if store.get_config(experiment_id) is None:
        raise HTTPException(status_code=404, detail="experiment not found")
    return [a.model_dump(mode="json") for a in store.get_artifacts(experiment_id)]


@router.get("/experiments/{experiment_id}/artifacts/{name}")
def download_artifact(experiment_id: str, name: str, request: Request) -> FileResponse:
    store = _store(request)
    for artifact in store.get_artifacts(experiment_id):
        if artifact.name == name:
            path = Path(artifact.path)
            if not path.is_file():
                raise HTTPException(status_code=404, detail="artifact file missing on disk")
            return FileResponse(path, media_type=artifact.media_type, filename=name)
    raise HTTPException(status_code=404, detail="artifact not found")


@router.get("/experiments/{experiment_id}/patch")
def download_patch(experiment_id: str, request: Request) -> PlainTextResponse:
    results = _store(request).get_results(experiment_id)
    if not results:
        raise HTTPException(status_code=404, detail="experiment not found")
    patches = [r.git_patch for r in results if r.git_patch]
    return PlainTextResponse("\n".join(patches), media_type="text/x-diff")
