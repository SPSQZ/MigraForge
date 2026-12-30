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

## TEAM_HANDOFF.md Integration (implemented)

### Setup

```bash
cd 3_migration_engine
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Build the three pinned, offline-capable worker images:
docker build --network=host -f sandbox_images/python.Dockerfile -t migration-engine-python:latest sandbox_images
docker build --network=host -f sandbox_images/rust.Dockerfile -t migration-engine-rust:latest sandbox_images
docker build --network=host -f sandbox_images/go.Dockerfile -t migration-engine-go:latest sandbox_images
# Run:
uvicorn app.handoff_main:app --host 127.0.0.1 --port 8003
# Test:
python3 -m pytest
```

Env: `MOCK_LLM=true`, `MOCK_SANDBOX=false`, `SANDBOX_BACKEND=docker`, `M2_BASE_URL=http://127.0.0.1:8002`, `DATABASE_URL=sqlite:///./migration_runs.db`, `ARTIFACTS_DIR=./artifacts`, `WORKSPACE_DIR=./workspaces`, `SANDBOX_MEMORY_MB=1024`, `SANDBOX_CPUS=2`, `SANDBOX_PIDS_LIMIT=256`. No secrets required in mock mode.

### Compatibility runner (M2 -> M3)

Request `POST /runner/compatibility`:

```json
{"target": "go", "package": "gonum.org/v1/gonum", "suite_id": "dot-v1", "timeout_s": 10}
```

Response:

```json
{"suite_id": "dot-v1", "status": "failed", "passed": 3, "total": 4, "failed_cases": ["unequal_lengths"]}
```

`guard_lengths: true` applies the bounded repair that turns the unguarded 3/4 result into 4/4. Suite definition: `GET /runner/suites/dot-v1`; read-only expected values live in `fixtures/dot_v1.json` and `fixtures/score_repo/`.

#### Scope-specific suites (feature-wise, never whole-project)

Docker verification targets **one selected function/slice**, not an entire repository. `SuiteDefinition` carries `fn` (candidate driver function name), `arg_order` (which named `case.inputs` keys to pass positionally), `scope_id`, and up to 64 cases; `_suite_script` builds the JSON-lines payload dynamically from those fields. To verify a custom scope:

1. `POST /runner/suites` with a `SuiteDefinition` (persisted read-only under `ARTIFACTS_DIR/suites`, also served by `GET /runner/suites/{suite_id}`), **or** pass it inline as `suite` in `POST /runner/compatibility`.
2. Call `POST /runner/compatibility` with `suite_id` (or inline `suite`). `execute_suite` accepts `source_dir` and `candidate_writer` for wiring a scope-specific candidate into the same isolated worker.

The built-in `dot-v1` fixture keeps `fn="score"` and `arg_order=["x", "w"]`, so existing M2/M4 requests are unchanged. Lab & Export remains zero-Docker by default (`MOCK_SANDBOX=true`, `smoke_test_e2e.py --no-docker`).

### Experiments, events, results, export

- `POST /experiments` with `scope_id`, `mapping_ids`, `source` (`"live" | "synthetic"`), `repair_budget`, `timeout_s`, `warmup`, `repetitions` → `{"run_id": "...", "source": "synthetic"}`.
- `GET /experiments/{run_id}/events` — SSE stream; each event has `run_id`, `target`, `stage`, `attempt`, `status`, `message` (scrubbed of host paths and credential-like content).
- `GET /experiments/{run_id}` — stored final result (`schema_version: 1`, `results[]` with `build_ok`, `passed`, `total`, `runtime_ms`, `peak_ram_mb`, `cpu_pct` for python/rust/go).
- `GET /experiments/{run_id}/detail` — mappings, versions, warm-up/repetitions, timing scope, build time, repair attempts, `baseline_ok`.
- `GET /experiments/{run_id}/export` — zip of generated code, build/run logs, and exported artifacts.

Mappings are fetched from M2 `GET /dependencies/{mapping_id}`; if M2 is unavailable the mapping is recorded as `unverified` and default pinned packages are used. A failing Python baseline sets `baseline_ok: false` (`status: "blocked_baseline_failed"`) so M2 blocks comparison. Failed/timed-out targets have empty `runtime_ms` and `null` peak/cpu. Fixture suite `dot-v1` is always labeled `synthetic`, never `live`.

### Measurement method

- Equal limits per target: `--network none`, 1024 MB memory, 2 CPUs, 256 PIDs, same timeout.
- Versions: `python 3.12 / numpy 2.2.6`, `rustc 1.83 / ndarray 0.16.1`, `go 1.23 / gonum v0.15.0`, all pre-baked in the images.
- `runtime_ms` = end-to-end JSON-lines subprocess bridge inside the isolated Docker worker (startup + JSON parse/print included); build time is recorded separately in `detail.build_time_ms` and excluded from runtime.
- `peak_ram_mb` from `/sys/fs/cgroup/memory.peak`; `cpu_pct` from `/sys/fs/cgroup/cpu.stat` `usage_usec` over wall clock.
- Warm-up cases are discarded; `repetitions` measured passes are averaged into `runtime_ms`.

### Security

Only the per-experiment workspace is mounted; host credentials, `~/.ssh`, env secrets, and the original repo are never mounted. Containers run as the host UID/GID with `cap_drop=ALL`, `no-new-privileges`, `/tmp` 64 MB `noexec` tmpfs, and no network during build/execution.

---

Feel free to structure the internals of this folder however works best for you.
