"""End-to-end HTTP smoke test chaining M1 (8001) -> M2 (8002) -> M3 (8003).

Usage:
  1. Start services (e.g. `.\\start_all.ps1`)
  2. Run:
       python smoke_test_e2e.py              # auto-detects whether Docker worker images are live
       python smoke_test_e2e.py --no-docker  # verify all HTTP links without requiring Docker
       python smoke_test_e2e.py --require-docker  # fail if Docker runner/experiment cannot execute
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent
SCORE_REPO = (REPO_ROOT / "3_migration_engine" / "fixtures" / "score_repo").resolve()
HANDOFF_MD = REPO_ROOT / "TEAM_HANDOFF.md"


def _load_handoff_synthetic_run() -> dict:
    blocks = [
        json.loads(block)
        for block in re.findall(r"```json\s*(.*?)```", HANDOFF_MD.read_text(encoding="utf-8"), re.DOTALL)
    ]
    return next(b for b in blocks if "workload_id" in b and "results" in b)


def _check_health(client: httpx.Client, name: str, base_url: str) -> dict:
    resp = client.get(f"{base_url}/health", headers={"Origin": "http://127.0.0.1:5173"})
    resp.raise_for_status()
    cors = resp.headers.get("access-control-allow-origin")
    if cors != "*":
        raise AssertionError(f"{name} missing CORS header (got {cors!r})")
    data = resp.json()
    print(f"[PASS] {name} /health -> {data} (CORS OK)")
    return data


def _docker_images_ready() -> bool:
    try:
        import docker  # type: ignore[import-not-found]

        dclient = docker.from_env()
        tags = {tag for img in dclient.images.list() for tag in img.tags}
        required = {
            "migration-engine-python:latest",
            "migration-engine-rust:latest",
            "migration-engine-go:latest",
        }
        return required <= tags
    except Exception:
        return False


def _wait_for_experiment(client: httpx.Client, m3_url: str, run_id: str, timeout_s: int = 120) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        resp = client.get(f"{m3_url}/experiments/{run_id}/detail")
        if resp.status_code == 200:
            detail = resp.json()
            if detail.get("status") in {"completed", "failed", "blocked_baseline_failed"}:
                return detail
        time.sleep(0.5)
    raise TimeoutError(f"Experiment {run_id} did not finish within {timeout_s}s")


def main() -> int:
    parser = argparse.ArgumentParser(description="MigraForge M1 -> M2 -> M3 HTTP E2E smoke test.")
    parser.add_argument("--m1-url", default=os.getenv("M1_BASE_URL", "http://127.0.0.1:8001"))
    parser.add_argument("--m2-url", default=os.getenv("M2_BASE_URL", "http://127.0.0.1:8002"))
    parser.add_argument("--m3-url", default=os.getenv("M3_BASE_URL", "http://127.0.0.1:8003"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--no-docker", action="store_true", help="Skip live Docker execution checks.")
    group.add_argument("--require-docker", action="store_true", help="Fail if Docker images are unavailable.")
    args = parser.parse_args()

    m1 = args.m1_url.rstrip("/")
    m2 = args.m2_url.rstrip("/")
    m3 = args.m3_url.rstrip("/")

    docker_ok = False if args.no_docker else _docker_images_ready()
    if args.require_docker and not docker_ok:
        print("[FAIL] --require-docker specified, but Docker daemon or worker images are unavailable.")
        return 1

    with httpx.Client(timeout=30.0) as client:
        # 1. Health + CORS on all three services.
        _check_health(client, "M1", m1)
        _check_health(client, "M2", m2)
        _check_health(client, "M3", m3)

        # 2. M1: import local score_repo and create scope score-v1.
        repo_resp = client.post(f"{m1}/repositories", json={"url": str(SCORE_REPO)})
        repo_resp.raise_for_status()
        repo = repo_resp.json()
        assert "scores" not in repo["external_dependencies"], repo["external_dependencies"]
        assert "numpy" in repo["external_dependencies"], repo["external_dependencies"]

        scope_resp = client.post(
            f"{m1}/scopes",
            json={
                "repo_id": repo["repo_id"],
                "scope_id": "score-v1",
                "path": "scores.py",
                "symbol": "score",
            },
        )
        scope_resp.raise_for_status()
        scope = scope_resp.json()
        assert scope["imports"] == ["numpy"], scope["imports"]
        assert "report.py:summary" in scope["affected_callers"], scope["affected_callers"]
        assert "test_scores.py" in scope["affected_tests"], scope["affected_tests"]
        get_scope = client.get(f"{m1}/scopes/score-v1")
        get_scope.raise_for_status()
        print(
            f"[PASS] M1 /repositories -> /scopes/score-v1 "
            f"(deps={scope['imports']}, callers={scope['affected_callers']}, tests={scope['affected_tests']})"
        )

        # 3. M2 -> M1 (and M2 -> M3 /runner/compatibility when Docker is live).
        analyze_resp = client.post(
            f"{m2}/dependencies/analyze",
            json={
                "scope_id": "score-v1",
                "targets": ["rust", "go"],
                "use_live_apis": False,
                "run_compatibility_tests": docker_ok,
            },
        )
        analyze_resp.raise_for_status()
        analysis = analyze_resp.json()
        mappings = analysis["mappings"]
        assert len(mappings) == 2, mappings
        by_target = {m["target"]: m for m in mappings}
        assert by_target["rust"]["package"] == "ndarray"
        assert by_target["go"]["package"] == "gonum.org/v1/gonum"
        assert by_target["go"]["version"] == "v0.15.0"

        for target, mapping in by_target.items():
            fetched = client.get(f"{m2}/dependencies/{mapping['mapping_id']}")
            fetched.raise_for_status()
            assert fetched.json()["mapping_id"] == mapping["mapping_id"]
        print(
            "[PASS] M2 /dependencies/analyze (fetched scope-v1 from M1) + GET /dependencies/{mapping_id} "
            f"(rust={by_target['rust']['compatibility']}, go={by_target['go']['compatibility']})"
        )

        # 4. M3 suite endpoint.
        suite_resp = client.get(f"{m3}/runner/suites/dot-v1")
        suite_resp.raise_for_status()
        suite = suite_resp.json()
        assert suite["expected_tests"] == 4
        print(f"[PASS] M3 GET /runner/suites/dot-v1 (expected_tests={suite['expected_tests']}, source={suite['source']})")

        # 5. Live Docker experiment path OR explicit synthetic analytics verification.
        if docker_ok:
            # Verify unguarded vs guarded compatibility runner contract.
            run_go = client.post(
                f"{m3}/runner/compatibility",
                json={"target": "go", "package": "gonum.org/v1/gonum", "suite_id": "dot-v1", "timeout_s": 30},
            )
            run_go.raise_for_status()
            print(f"[PASS] M3 POST /runner/compatibility (go unguarded) -> {run_go.json()}")

            exp_resp = client.post(
                f"{m3}/experiments",
                json={
                    "scope_id": "score-v1",
                    "mapping_ids": [by_target["rust"]["mapping_id"], by_target["go"]["mapping_id"]],
                    "source": "synthetic",
                    "repair_budget": 1,
                    "timeout_s": 30,
                    "warmup": 0,
                    "repetitions": 1,
                },
            )
            exp_resp.raise_for_status()
            run_id = exp_resp.json()["run_id"]
            detail = _wait_for_experiment(client, m3, run_id)
            assert detail["status"] == "completed", detail
            print(f"[PASS] M3 experiment {run_id} completed (build_time_ms={detail['build_time_ms']})")

            # Verify SSE stream and export zip.
            events_resp = client.get(f"{m3}/experiments/{run_id}/events")
            events_resp.raise_for_status()
            assert "data: " in events_resp.text
            export_resp = client.get(f"{m3}/experiments/{run_id}/export")
            export_resp.raise_for_status()
            assert len(export_resp.content) > 0
            print(f"[PASS] M3 SSE events & export.zip ({len(export_resp.content)} bytes)")

            # M2 reads M3's stored run directly by run_id.
            cmp_resp = client.post(f"{m2}/analytics/compare", json={"run_id": run_id})
            cmp_resp.raise_for_status()
            roi_resp = client.post(f"{m2}/analytics/roi", json={"run_id": run_id, "priority_preset": "balanced"})
            roi_resp.raise_for_status()
            print(
                f"[PASS] M2 -> M3 /analytics/compare & /analytics/roi "
                f"(eligible={cmp_resp.json()['eligible']}, rec={roi_resp.json()['recommendation']})"
            )
        else:
            print(
                "[SKIP] M3 Docker runner & live experiment execution skipped "
                "(Docker daemon or migration-engine-* images not available)."
            )
            # Verify M2 /analytics/compare and /analytics/roi over HTTP with TEAM_HANDOFF synthetic fixture.
            synthetic = _load_handoff_synthetic_run()
            benchmarks = [
                {
                    "target_language": row["target"],
                    "execution_time_ms": sorted(row["runtime_ms"])[len(row["runtime_ms"]) // 2]
                    if row["runtime_ms"]
                    else None,
                    "workload_id": synthetic["workload_id"],
                    "expected_tests": synthetic["expected_tests"],
                    "build_success": row["build_ok"],
                    "tests_passed": row["passed"],
                    "tests_total": row["total"],
                    "peak_ram_mb": row["peak_ram_mb"],
                    "avg_cpu_pct": row["cpu_pct"],
                    "data_origin": "synthetic_fixture",
                }
                for row in synthetic["results"]
            ]
            cmp_resp = client.post(
                f"{m2}/analytics/compare",
                json={"project_name": "score-v1", "benchmarks": benchmarks},
            )
            cmp_resp.raise_for_status()
            cmp_data = cmp_resp.json()
            assert cmp_data["fastest_valid_target"] == "rust", cmp_data
            roi_resp = client.post(
                f"{m2}/analytics/roi",
                json={"comparison": cmp_data, "priority_preset": "performance_first"},
            )
            roi_resp.raise_for_status()
            rec = roi_resp.json()["recommendation"]
            assert rec["recommended_target"] == "rust", rec
            print(
                f"[PASS] M2 /analytics/compare & /analytics/roi (synthetic TEAM_HANDOFF fixture) "
                f"-> fastest_valid={cmp_data['fastest_valid_target']}, rec={rec['recommended_target']}"
            )

    print("\nE2E smoke test PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
