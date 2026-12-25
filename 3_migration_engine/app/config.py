"""FastAPI configuration loaded from environment variables; never stores secrets in config models."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    llm_provider: str | None = os.getenv("LLM_PROVIDER") or None
    llm_model: str | None = os.getenv("LLM_MODEL") or None
    llm_api_key: str | None = os.getenv("LLM_API_KEY") or None
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.2"))
    llm_max_tokens: int = int(os.getenv("LLM_MAX_TOKENS", "4096"))
    mock_llm: bool = _bool("MOCK_LLM", True)
    mock_sandbox: bool = _bool("MOCK_SANDBOX", True)
    sandbox_backend: str = os.getenv("SANDBOX_BACKEND", "auto")
    sandbox_memory_mb: int = int(os.getenv("SANDBOX_MEMORY_MB", "1024"))
    sandbox_cpus: float = float(os.getenv("SANDBOX_CPUS", "2"))
    sandbox_pids_limit: int = int(os.getenv("SANDBOX_PIDS_LIMIT", "256"))
    build_timeout_s: float = float(os.getenv("BUILD_TIMEOUT_S", "300"))
    test_timeout_s: float = float(os.getenv("TEST_TIMEOUT_S", "60"))
    benchmark_timeout_s: float = float(os.getenv("BENCHMARK_TIMEOUT_S", "120"))
    repair_budget: int = int(os.getenv("REPAIR_BUDGET", "3"))
    network_install_phase: bool = _bool("NETWORK_INSTALL_PHASE", True)
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./migration_experiment.db")
    artifacts_dir: Path = Path(os.getenv("ARTIFACTS_DIR", "./artifacts"))
    workspace_dir: Path = Path(os.getenv("WORKSPACE_DIR", "./workspaces"))

    @property
    def db_path(self) -> str:
        url = self.database_url
        if url.startswith("sqlite:///"):
            return url[len("sqlite:///"):]
        if url.startswith("sqlite://"):
            return url[len("sqlite://"):]
        return url


def get_settings() -> Settings:
    return Settings()
