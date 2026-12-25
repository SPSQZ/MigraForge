from __future__ import annotations

from ..context_builder import MigrationContext
from ..llm.client import LLMClient
from ..llm.prompts import test_generation_prompt
from ..shared.schemas import ExperimentConfig, TestCaseSpec


def generate_tests(
    config: ExperimentConfig,
    context: MigrationContext | None = None,
    llm_client: LLMClient | None = None,
    count: int = 6,
) -> list[TestCaseSpec]:
    contracts = config.interface_contracts or (context.interface_contracts if context else [])
    default_entrypoint = contracts[0].name if contracts else None
    tests = [
        t.model_copy(update={
            "source": "existing",
            "entrypoint": t.entrypoint or default_entrypoint,
            "name": t.name or (f"{t.entrypoint or default_entrypoint}(...)" if default_entrypoint else None),
        })
        for t in config.tests
    ]
    existing_ids = {t.id for t in tests}
    if llm_client is not None and not llm_client.mock:
        prompt = test_generation_prompt(context.rendered if context else str(config), context.target if context else "target", count)
        try:
            from pydantic import BaseModel, Field

            class GeneratedTests(BaseModel):
                tests: list[TestCaseSpec] = Field(default_factory=list)

            bundle = llm_client.generate_structured(prompt, GeneratedTests)
            for i, t in enumerate(bundle.tests):
                tid = t.id or f"gen-{i}"
                if tid not in existing_ids:
                    tests.append(t.model_copy(update={"id": tid, "source": "generated"}))
                    existing_ids.add(tid)
            return tests
        except Exception:
            pass

    idx = 0
    for contract in contracts:
        int_inputs = [i.name for i in contract.inputs if "int" in i.data_type.lower()]
        float_inputs = [i.name for i in contract.inputs if "float" in i.data_type.lower() or "double" in i.data_type.lower()]
        other_inputs = [i.name for i in contract.inputs if i.name not in int_inputs and i.name not in float_inputs]
        if not contract.inputs:
            continue
        if len(int_inputs) == 1 and not float_inputs and not other_inputs:
            for val in (0, 1, 2, 5, 10):
                tid = f"gen-{contract.name}-{idx}"
                idx += 1
                if tid not in existing_ids:
                    tests.append(TestCaseSpec(id=tid, name=f"{contract.name}({val})", inputs={int_inputs[0]: val}, source="generated", entrypoint=contract.name))
                    existing_ids.add(tid)
        else:
            for val in (0, 1, 2, 5):
                inputs = {name: val for name in int_inputs}
                inputs.update({name: float(val) for name in float_inputs})
                inputs.update({name: val for name in other_inputs})
                tid = f"gen-{contract.name}-{idx}"
                idx += 1
                if tid not in existing_ids:
                    tests.append(TestCaseSpec(id=tid, name=f"{contract.name}({val})", inputs=inputs, source="generated", entrypoint=contract.name))
                    existing_ids.add(tid)
    return tests
