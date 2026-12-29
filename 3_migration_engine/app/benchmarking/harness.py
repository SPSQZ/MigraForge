from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

try:
    import resource  # type: ignore[import-not-found]
except ImportError:  # Windows does not ship POSIX resource module.
    resource = None


@dataclass
class WorkloadMeasurement:
    execution_time_ms: float
    cpu_time_ms: float
    peak_memory_mb: float
    startup_time_ms: float
    iterations: int
    warmup_iterations: int
    notes: str = ""


def run_workload(
    binary: Path | str,
    payloads: list[str],
    warmup_iterations: int = 2,
    iterations: int = 10,
    timeout_s: float = 30.0,
) -> WorkloadMeasurement:
    bin_path = Path(binary)
    for _ in range(warmup_iterations):
        for payload in payloads:
            subprocess.run([str(bin_path)], input=payload, capture_output=True, text=True, timeout=timeout_s)

    t0 = time.perf_counter()
    c0 = resource.getrusage(resource.RUSAGE_CHILDREN) if resource is not None else None
    for _ in range(iterations):
        for payload in payloads:
            subprocess.run([str(bin_path)], input=payload, capture_output=True, text=True, timeout=timeout_s)
    wall_ms = (time.perf_counter() - t0) * 1000.0
    if resource is not None and c0 is not None:
        c1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu_ms = ((c1.ru_utime - c0.ru_utime) + (c1.ru_stime - c0.ru_stime)) * 1000.0
        peak_mb = c1.ru_maxrss / 1024.0
        notes = "per-invocation averages; peak_memory_mb uses cumulative child ru_maxrss approximation"
    else:
        cpu_ms = 0.0
        peak_mb = 0.0
        notes = "per-invocation wall time only; POSIX resource module unavailable on this OS"

    s0 = time.perf_counter()
    subprocess.run([str(bin_path)], input="", capture_output=True, text=True, timeout=timeout_s)
    startup_ms = (time.perf_counter() - s0) * 1000.0
    invocations = max(1, iterations * len(payloads))
    return WorkloadMeasurement(
        execution_time_ms=round(wall_ms / invocations, 4),
        cpu_time_ms=round(cpu_ms / invocations, 4),
        peak_memory_mb=round(peak_mb, 4),
        startup_time_ms=round(startup_ms, 4),
        iterations=iterations,
        warmup_iterations=warmup_iterations,
        notes=notes,
    )
