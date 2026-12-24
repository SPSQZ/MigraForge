# Migration Experiment Engine

**Owner:** Member 3  
**Core Areas:** AI Migration, Migration Simulator & Functional Validation

This module runs isolated migration experiments — generating target-language code, building and repairing it, validating outputs against the original implementation, and collecting raw performance benchmarks.

## Responsibilities

- Manage isolated workspaces without modifying the original repository
- Integrate configurable LLM / coding models for code translation
- Build migration context from source code, dependencies, and interface contracts
- Generate target-language implementations and interoperability bridges (bindings, REST, gRPC, or subprocess)
- Install dependencies and compile candidates in isolated sandboxes (with resource/time limits)
- Run bounded AI repair loops for build and test failures
- Validate functional equivalence (original vs. migrated outputs)
- Collect raw runtime, CPU, and memory benchmarks (and support reusable sandbox runs for compatibility testing)
- Export migrated code, logs, and Git patches
- Expose backend APIs for experiment execution and live status updates

## Inputs & Outputs

- **Input:** Selected source code, interface contracts, target language, and replacement dependencies
- **Output:** Migrated source code, build and test results, raw metrics, and logs
- **Shared Schemas:** `ExperimentConfig`, `ExperimentResult`, `ValidationResult`, `BenchmarkMetrics` *(shared with Member 2)*

## Suggested Stack

Python, FastAPI, PydanticAI, LLM APIs, Docker, subprocess, native compilers/test runners, `pytest`, `psutil`, SSE

---

Feel free to structure the internals of this folder however works best for you.
