from __future__ import annotations

import importlib.util
import os
import time
from typing import Any, Callable, TypeVar

from pydantic import BaseModel

from ..config import Settings, get_settings
from ..shared.schemas import LLMConfig
from .prompts import SYSTEM_PROMPT

T = TypeVar("T", bound=BaseModel)

PROVIDER_PREFIX = {
    "google": "google",
    "gemini": "google",
    "google-gla": "google",
    "openai": "openai",
    "openai-chat": "openai-chat",
    "anthropic": "anthropic",
    "xai": "xai",
    "grok": "xai",
    "ollama": "ollama",
}


class LLMConfigError(RuntimeError):
    pass


class LLMClient:
    """Configurable PydanticAI wrapper with deterministic mock mode and retries.

    Provider and model come from LLMConfig or env (LLM_PROVIDER/LLM_MODEL); no
    provider or model is hardcoded. API keys are read from env by the provider
    SDK or LLM_API_KEY, never stored in ExperimentConfig.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        llm_config: LLMConfig | None = None,
        mock_responder: Callable[[str, type[T]], T] | None = None,
        max_retries: int = 2,
    ) -> None:
        self.settings = settings or get_settings()
        self.llm_config = llm_config or LLMConfig()
        self.provider = (self.llm_config.provider or self.settings.llm_provider or "").strip().lower() or None
        self.model_name = (self.llm_config.model or self.settings.llm_model or "").strip() or None
        self.temperature = self.llm_config.temperature or self.settings.llm_temperature
        self.max_tokens = self.llm_config.max_tokens or self.settings.llm_max_tokens
        self.base_url = self.llm_config.base_url
        self.mock = self.settings.mock_llm
        self.mock_responder = mock_responder
        self.max_retries = max_retries
        self.calls: list[str] = []

    def _resolve_agent(self, output_type: type[T], system: str | None = None) -> Any:
        if importlib.util.find_spec("pydantic_ai") is None:
            raise LLMConfigError("pydantic-ai is not installed; set MOCK_LLM=true or install pydantic-ai")
        from pydantic_ai import Agent, ModelSettings

        if not self.provider or not self.model_name:
            raise LLMConfigError("LLM_PROVIDER and LLM_MODEL must be set when MOCK_LLM=false")
        if self.base_url:
            from pydantic_ai.models.openai import OpenAIModel
            from pydantic_ai.providers.openai import OpenAIProvider

            model: Any = OpenAIModel(
                self.model_name,
                provider=OpenAIProvider(base_url=self.base_url, api_key=self.settings.llm_api_key),
            )
        else:
            prefix = PROVIDER_PREFIX.get(self.provider, self.provider)
            model = f"{prefix}:{self.model_name}" if ":" not in self.model_name else self.model_name
        settings_obj = ModelSettings(temperature=self.temperature, max_tokens=self.max_tokens)
        return Agent(
            model,
            output_type=output_type,
            system_prompt=system or SYSTEM_PROMPT,
            model_settings=settings_obj,
        )

    def generate_structured(self, prompt: str, output_type: type[T], system: str | None = None) -> T:
        self.calls.append(prompt)
        if self.mock:
            if self.mock_responder is not None:
                return self.mock_responder(prompt, output_type)
            raise LLMConfigError("no mock_responder configured for MOCK_LLM=true")
        agent = self._resolve_agent(output_type, system)
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                result = agent.run_sync(prompt)
                return output_type.model_validate(result.output)
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.5 * (2 ** attempt))
        raise LLMConfigError(f"LLM call failed after {self.max_retries + 1} attempts: {last_exc}")


class MockLLMClient(LLMClient):
    """Deterministic LLM client for tests and frontend integration."""

    def __init__(self, responder: Callable[[str, type[T]], T], settings: Settings | None = None) -> None:
        cfg = settings or Settings(mock_llm=True, mock_sandbox=True)
        super().__init__(settings=cfg, mock_responder=responder)


def env_llm_config(settings: Settings | None = None) -> LLMConfig:
    cfg = settings or get_settings()
    return LLMConfig(
        provider=cfg.llm_provider,
        model=cfg.llm_model,
        temperature=cfg.llm_temperature,
        max_tokens=cfg.llm_max_tokens,
        base_url=os.getenv("LLM_BASE_URL"),
    )
