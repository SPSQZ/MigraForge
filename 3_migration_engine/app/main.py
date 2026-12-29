"""FastAPI app factory for the Migration Experiment Engine service."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import router as api_router
from .config import Settings, get_settings
from .database import ExperimentStore
from .experiment_manager import ExperimentManager


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if hasattr(app.state, "store"):
            app.state.store.close()
        app.state.settings = cfg
        app.state.store = ExperimentStore(cfg.db_path)
        app.state.manager = ExperimentManager(app.state.store, cfg)
        cfg.artifacts_dir.mkdir(parents=True, exist_ok=True)
        cfg.workspace_dir.mkdir(parents=True, exist_ok=True)
        yield
        app.state.manager.shutdown()
        app.state.store.close()

    app = FastAPI(title="Migration Experiment Engine", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = cfg
    app.state.store = ExperimentStore(cfg.db_path)
    app.state.manager = ExperimentManager(app.state.store, cfg)
    cfg.artifacts_dir.mkdir(parents=True, exist_ok=True)
    cfg.workspace_dir.mkdir(parents=True, exist_ok=True)
    app.include_router(api_router)
    return app


app = create_app()
