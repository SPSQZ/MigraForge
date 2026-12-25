from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .code_migrator import GeneratedCodeBundle, MigrationError
from .context_builder import MigrationContext
from .llm.client import LLMClient
from .llm.prompts import repair_prompt
from .shared.schemas import FileRole, GeneratedFile


@dataclass
class RepairOutcome:
    files: list[GeneratedFile]
    attempts: int
    repaired: bool
    final_log: str
    exhausted: bool


class RepairLoop:
    """Bounded LLM-driven repair of generated target files after build/test failures."""

    def __init__(self, llm_client: LLMClient | None = None, budget: int = 3) -> None:
        self.llm_client = llm_client
        self.budget = max(0, budget)

    def run(
        self,
        context: MigrationContext,
        files: list[GeneratedFile],
        check: callable,
        cancel_check: callable | None = None,
    ) -> RepairOutcome:
        current = list(files)
        attempts = 0
        last_log = ""
        initial_ok, last_log = check(current)
        if initial_ok:
            return RepairOutcome(current, 0, False, last_log, False)

        can_repair = self.llm_client is not None and not self.llm_client.mock
        if not can_repair:
            return RepairOutcome(
                current, 0, False,
                last_log + "\n[repair skipped: MOCK_LLM=true or no LLM client configured]",
                False,
            )
        while attempts < self.budget:
            if cancel_check and cancel_check():
                return RepairOutcome(current, attempts, False, "cancelled during repair", False)
            attempts += 1
            prompt = repair_prompt(
                last_log,
                context.rendered,
                [f.model_dump() for f in current],
                context.target,
            )
            try:
                bundle = self.llm_client.generate_structured(prompt, GeneratedCodeBundle)
            except Exception as exc:
                return RepairOutcome(current, attempts, False, last_log + f"\n[repair LLM error: {exc}]", True)
            if not bundle.files:
                return RepairOutcome(current, attempts, False, last_log + "\n[repair returned no files]", True)
            for f in bundle.files:
                rel = Path(f.path)
                if rel.is_absolute() or ".." in rel.parts:
                    raise MigrationError(f"unsafe repaired path: {f.path}")
                if f.role == FileRole.MIGRATED:
                    f.language = context.target
            current = bundle.files
            ok, last_log = check(current)
            if ok:
                return RepairOutcome(current, attempts, True, last_log, False)
        return RepairOutcome(current, attempts, False, last_log, True)
