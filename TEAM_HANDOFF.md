# MigraForge | Four-person kickoff


**First demo goal** — Select a Python function in a small repository, see who calls it, check library alternatives, watch the agent build and test Rust and Go, then decide whether to migrate. Export the code, patch and evidence. Keeping Python is a successful outcome.

## What to deliver first

| Owner and folder | First handoff on Dec 24 | How another member checks it |
| --- | --- | --- |
| **M1 · Repository** `1_repo_intelligence/` | Choose a team-owned sample with a caller and tests. Share a scope example with source, imports, signature, affected callers and tests. | M2 can identify the operation from the snippet. M4 can draw the edge from the caller to the selected function. |
| **M2 · Analytics and lead** `2_dependency_analytics/` | Give M3 a mapping for each target and M4 one example report. Agree on benchmark fields with M3. Coordinate root files and submission. | M3 can prepare dependencies. M4 can explain why an invalid candidate lost and show missing costs as unknown. |
| **M3 · Experiment engine** `3_migration_engine/` | Share the compatibility runner interface, a progress event and a final result for all three languages. Own execution, repair limits, run storage and code export. | M2 can process real and failed runs through the same interface. M4 can reload a run by ID. |
| **M4 · UI and demo** `4_frontend/` | Build one path from scope through results using the other members' examples. Show running, failed and unverified states. | A teammate can select a function, follow a run and see the recommendation and reason. |

Use one branch and pull request per change. Keep edits in your folder. M2 handles shared changes and fills the empty root `.gitignore` before local environments, uploads or secrets get staged. Each owner puts examples and run/test commands in their folder. Change a shared field together with its consumers.

## One shared example

Use a small weighted-score function calling [NumPy dot](https://numpy.org/doc/stable/reference/generated/numpy.dot.html) on two one-dimensional vectors of finite floats. Try [Rust ndarray](https://docs.rs/ndarray/latest/ndarray/linalg/trait.Dot.html) and [Go Gonum](https://pkg.go.dev/gonum.org/v1/gonum/floats#Dot). These are candidates until M3 runs M2's compatibility cases.

| Inputs | Expected outcome |
| --- | --- |
| `[1, 2]` and `[3, 4]` | `11` |
| `[-1, 2]` and `[2, 1]` | `0` |
| `[]` and `[]` | `0` |
| `[1]` and `[1, 2]` | Controlled length error in every implementation. Catch it before a native panic. |

Agree on float tolerance and error mapping before generation. Keep expected outputs outside the agent's editable files. M2 checks operation compatibility separately from M3's full function tests. A catalog match starts as `unverified`. Flag archived projects such as [Gota](https://github.com/go-gota/gota) in the catalog.

## Proposed integration order

Run each backend from its own directory. M4 can use three configurable API base URLs. Keep the numeric names as folders because [Python import identifiers](https://docs.python.org/3/reference/lexical_analysis.html#names) cannot begin with digits. The routes below are proposals for the first working run.

1. **M1** accepts a GitHub URL for the sample in `POST /repositories`. M4 sends the selected path and symbol to `POST /scopes`. M1 returns a stable `scope_id` tied to a revision. M2 and M3 read `GET /scopes/{scope_id}`. Use an upload for local browser input when supported.
2. **M2** receives `scope_id` and `targets` at `POST /dependencies/analyze`. Resolve aliases, identify operations, propose packages and provide pinned manifest entries. Call M3's internal runner with a test case and candidate. Return a `mapping_id`, coverage gaps and test status per target. If the runner is down, keep the result unverified.
3. **M3** accepts `scope_id` and mapping IDs at `POST /experiments`, fetches the mappings from M2 at `GET /dependencies/{mapping_id}` and returns a `run_id`. Store the Python baseline, targets and trace together. Expose `GET /experiments/{run_id}` and stream progress at `GET /experiments/{run_id}/events`. Each event carries `run_id`, `target`, `stage`, `attempt`, `status` and a safe message.
4. **M4** sends `run_id` to M2's `POST /analytics/compare` and `POST /analytics/roi`, with priorities and optional cost inputs for ROI. M2 reads the stored M3 measurements. M4 shows the reasoning, downloads M2's report and links to M3's code, logs and patch.

### One example across all four folders

**Synthetic test data only.** These examples exercise the integrations. Never present them as a measured run.

<details>
<summary>Example requests and responses for the first UI test</summary>

Each named object shows one message in order. The fixture omits package versions and manifest contents. M2 and M3 must agree on tested versions before a real build.

```json
{
  "scope_response": {
    "scope_id": "score-v1",
    "revision": "fixture-v1",
    "path": "scores.py",
    "symbol": "score",
    "signature": "score(x, w) -> float",
    "source_code": "import numpy as np\n\ndef score(x, w):\n    return float(np.dot(x, w))",
    "imports": ["numpy"],
    "affected_callers": ["report.py:summary"],
    "affected_tests": ["test_scores.py"]
  },
  "analyze_request": {"scope_id":"score-v1", "targets":["rust","go"]},
  "runner_request": {"target":"go", "package":"gonum.org/v1/gonum", "suite_id":"dot-v1", "timeout_s":10},
  "runner_response": {"suite_id":"dot-v1", "status":"failed", "passed":3, "total":4, "failed_cases":["unequal_lengths"]},
  "analyze_response": {
    "scope_id": "score-v1",
    "mappings": [
      {"mapping_id":"map-rs", "target":"rust", "operation":"numpy.dot", "package":"ndarray", "compatibility":"passed"},
      {"mapping_id":"map-go", "target":"go", "operation":"numpy.dot", "package":"gonum.org/v1/gonum", "compatibility":"failed", "missing":["length error handling"]}
    ]
  },
  "experiment_request": {"scope_id":"score-v1", "mapping_ids":["map-rs","map-go"]},
  "experiment_response": {"run_id":"fixture-01", "status":"pending"},
  "event": {"run_id":"fixture-01", "target":"go", "stage":"validation", "attempt":2, "status":"failed", "message":"Length error case failed"},
  "compare_request": {"run_id":"fixture-01"},
  "compare_response": {"run_id":"fixture-01", "source":"synthetic", "baseline":"python", "eligible":["rust"], "speedup":{"rust":2.0}, "excluded":{"go":"3/4 tests passed"}},
  "roi_request": {"run_id":"fixture-01", "priority":"performance_first"},
  "roi_response": {"run_id":"fixture-01", "source":"synthetic", "recommendation":"rust", "reason":"Passed all tests with the lowest median runtime", "payback_months":null}
}
```

For this example, M2 supplies the four cases as `dot-v1` to M3's internal runner. A failed compatibility check can guide a repair attempt. M3 must report any unresolved gap. M2 excludes unresolved failures from recommendations. For a second UI test, make the Python baseline fail and expect a blocked comparison with no recommendation.

</details>

**M3's stored result** for the same example follows. M2 reads it by run ID.

```json
{
  "schema_version": 1,
  "source": "synthetic",
  "run_id": "fixture-01",
  "scope_id": "score-v1",
  "workload_id": "vectors-v1",
  "expected_tests": 4,
  "results": [
    {"target":"python", "build_ok":true, "passed":4, "total":4, "runtime_ms":[12,11,13], "peak_ram_mb":40, "cpu_pct":90},
    {"target":"rust",   "build_ok":true, "passed":4, "total":4, "runtime_ms":[6,7,5],    "peak_ram_mb":20, "cpu_pct":85},
    {"target":"go",     "build_ok":true, "passed":3, "total":4, "runtime_ms":[],         "peak_ram_mb":null, "cpu_pct":null}
  ]
}
```

**Expected check** — Rust passes with a median of 6 ms versus 12 ms for Python, giving 2× speedup. Go fails validation and receives no speedup or rank. Financial payback stays unknown.

- **M3** runs the same tests and workload under equal limits. Record versions, warm-up, repetitions and what timing includes. Separate build time and include bridge overhead for end-to-end results. Isolate baseline and generated code, restrict network and resources, and keep credentials out of workers. Use a reviewed demo repository for public runs. [Docker security guidance](https://docs.docker.com/engine/security/)
- **M2** requires a successful build and `passed == total == expected_tests > 0` on the same suite. Block comparisons if the baseline fails. Exclude failed, timed-out or incomplete targets. Only compute speedup for matching workloads with positive finite timings. Keep missing values unknown. Estimate payback as migration cost divided by positive monthly net savings, using explicit assumptions.
- **M4** labels live, replayed and synthetic data separately. On a live run, show M3's generate → build → test → repair or stop decision. Preserve failures and the retry count. Show the original Python option alongside eligible candidates.