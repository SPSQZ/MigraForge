# Dependency Intelligence & Analytics

**Owner:** Member 2  
**Core Areas:** Dependency Replacement Engine, Multi-Target Comparison & Migration ROI Analyzer

This FastAPI service analyzes Python dependencies, proposes Rust and Go alternatives, compares experiment results and explains when keeping Python is worthwhile. Static matches and mock checks remain **unverified** until a sandbox actually runs the tests.

## Run locally

From the repository root in PowerShell, use Python 3.11+ and keep the full repository available for the shared examples.

```powershell
Set-Location 2_dependency_analytics
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe run_demo.py
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8002
```

Open [API docs](http://127.0.0.1:8002/docs) or [health](http://127.0.0.1:8002/health). The offline demo uses synthetic benchmarks and a mock runner. Adding `--live` to the demo only enables public registry lookups. The test suite simulates other services and uses the shared JSON examples in [TEAM_HANDOFF.md](../TEAM_HANDOFF.md).

## Try it before teammates connect

In the API docs, send this body to `POST /dependencies/analyze`. It should identify `numpy.dot`, propose Rust and Go packages and return mapping IDs. Leave the service URLs unset for this offline example.

```json
{
  "scope_id": "score-v1",
  "targets": ["rust", "go"],
  "path": "scores.py",
  "source_code": "import numpy as np\n\ndef score(x, w):\n    return float(np.dot(x, w))"
}
```

For a standalone comparison, paste [the benchmark fixture](fixtures/mock_m3_benchmarks.json) into `POST /analytics/compare` or `POST /analytics/roi`. Rust should have the fastest valid time. C++ fails one test and receives no speedup. The [low-gain fixture](fixtures/mock_m3_low_gain_benchmarks.json) should recommend keeping Python with balanced priorities.

## Connect the team

Set service base URLs in the server environment before starting Uvicorn. Use URLs without the endpoint path. The service reads environment variables directly.

| Owner | Interface | What the service expects |
| --- | --- | --- |
| M1 | `M1_BASE_URL` · `GET /scopes/{scope_id}` | A matching scope ID and selected Python source with imports, either `path` + `source_code` or `files` containing path/content pairs. |
| M3 | `M3_BASE_URL` · `GET /experiments/{run_id}` | Completed version 1 run with provenance, workload ID, expected test count and one row per target. Include Python. Report any unresolved mapping failure as `compatibility: "failed"` in that row. |
| M3 | `POST /runner/compatibility` | Uses `M3_SANDBOX_URL` if provided, otherwise `M3_BASE_URL`. For NumPy dot, calls M3's `dot-v1` runner ([four cases](fixtures/dot-v1.json)) and expects status, passed count, total and failed case IDs. Other operations fall back to `POST /sandbox/compatibility-test` using `CompatibilityTestRequest` and `CompatibilityTestResponse` from [schemas.py](schemas.py). |
| M3 | `GET /dependencies/{mapping_id}` on M2 | Retrieve one mapping and its manifest. A failed package has no usable manifest. Use a single M2 worker for the demo. A restart or eviction after 512 mappings requires a fresh analysis. |
| M4 | `POST /dependencies/analyze` | Send `scope_id` and `targets`. Without inline source, M2 calls M1. Use `use_live_apis: true` only if external lookup is wanted. |
| M4 | `POST /analytics/compare` and `POST /analytics/roi` | Send `run_id` and optionally `priority` for ROI. The response includes a summary, provenance and a detailed `report`. Handle HTTP 409 as a blocked or unfinished run and 503 as a missing service configuration. |

### How to interpret a result

- Compare median times for the same workload with positive samples and the same nonempty test suite. Reject failed builds, timeouts and incomplete runs. A failed baseline blocks the decision.
- For standalone calls, use `files` without a scope ID for usage only, or `benchmarks` without a run ID for a detailed report. Treat client-supplied reports as local analysis. Use M3 run IDs for judge-facing evidence.
- Financial estimates require monthly infrastructure cost, the affected share, engineering rate and hours per target. The model averages runtime and memory savings when available and caps projected savings at 80%. A maintenance change also requires annual maintenance cost. Payback is unknown if monthly net savings are nonpositive.

## Responsibilities

- Analyze selected source code to extract required library operations
- Search GitHub and package registries (e.g., `crates.io`, Go modules) for candidate libraries
- Evaluate and test replacement compatibility (using the migration engine's sandbox when integrated)
- Rank candidates by operation coverage, sandbox evidence, community, license, maintenance and integration effort
- Generate target dependency configurations (`Cargo.toml`, `go.mod`, etc.)
- Analyze original baseline metrics and normalize raw benchmark data across targets
- Produce multi-target comparisons (Python vs. Rust vs. Go)
- Calculate migration ROI (benefits, effort, risk, recommendation — retaining the original stack is valid)
- Expose backend APIs for dependency and analytics workflows

## Inputs & Outputs

- **Input:** Selected source code, extracted dependencies, target languages, and raw experiment results
- **Output:** Dependency mappings with verification status, comparative statistics, migration scores, and recommendations
- **Shared Schemas:** `DependencyCandidate`, `DependencyMapping`, `ComparisonReport`, `MigrationROIReport`, `BenchmarkMetrics` *(shared with Member 3)*

## Stack

Python, FastAPI, Pydantic, HTTPX and pytest. Optional metadata comes from GitHub, crates.io and the Go module proxy. M3 owns code execution and model calls.
