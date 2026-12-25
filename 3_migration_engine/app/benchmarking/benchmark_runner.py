from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..shared.schemas import BenchmarkMetrics, TestCaseSpec
from .harness import run_workload


def build_payloads(tests: list[TestCaseSpec]) -> list[str]:
    payloads = []
    for test in tests:
        fn = test.entrypoint or (test.name or "").split("(")[0]
        payloads.append(json.dumps({"fn": fn, "args": list(test.inputs.values())}) + "\n")
    return payloads or ['{"fn":"","args":[]}\n']


class BenchmarkRunner:
    """Runs real measured workloads or explicitly marked synthetic mock-mode fixtures."""

    def __init__(self, synthetic: bool = False) -> None:
        self.synthetic = synthetic

    def benchmark(
        self,
        target: str,
        binary: Path | str | None = None,
        tests: list[TestCaseSpec] | None = None,
        iterations: int = 10,
        warmup_iterations: int = 2,
        timeout_s: float = 30.0,
    ) -> BenchmarkMetrics:
        now = datetime.now(timezone.utc).isoformat()
        if self.synthetic or binary is None or not Path(binary).exists():
            return BenchmarkMetrics(
                target=target,
                execution_time_ms=1.0,
                cpu_time_ms=0.8,
                peak_memory_mb=8.0,
                startup_time_ms=2.0,
                iterations=iterations,
                warmup_iterations=warmup_iterations,
                measured_at=now,
                notes="SYNTHETIC mock-mode fixture; not a measured benchmark",
                synthetic=True,
            )
        measurement = run_workload(
            binary,
            build_payloads(tests or []),
            warmup_iterations=warmup_iterations,
            iterations=iterations,
            timeout_s=timeout_s,
        )
        return BenchmarkMetrics(
            target=target,
            execution_time_ms=measurement.execution_time_ms,
            cpu_time_ms=measurement.cpu_time_ms,
            peak_memory_mb=measurement.peak_memory_mb,
            startup_time_ms=measurement.startup_time_ms,
            iterations=iterations,
            warmup_iterations=warmup_iterations,
            measured_at=now,
            notes=measurement.notes,
            synthetic=False,
        )
