from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .benchmarking import BenchmarkRunner
from .build_manager import BuildManager
from .code_migrator import CodeMigrator
from .config import Settings, get_settings
from .context_builder import ContextBuilder
from .database import ExperimentStore, utcnow
from .error_repair import RepairLoop
from .exporter import Exporter
from .interoperability import generate_interop
from .llm.client import LLMClient
from .sandbox import MockSandbox, WorkspaceManager, make_sandbox, tree_digest
from .shared.schemas import (
    BenchmarkMetrics,
    ExperimentConfig,
    ExperimentResult,
    ExperimentStatus,
    FinalValidationStatus,
    GeneratedFile,
    LogEntry,
    SSEEvent,
    TargetSpec,
    TestCaseSpec,
    ValidationResult,
)
from .validation import FunctionalTester, generate_tests


class ExperimentManager:
    """Orchestrates per-target migration, repair, validation, benchmarking and export.

    All work runs on isolated workspace copies; the original repository is never
    written to. Status transitions are persisted and emitted as SSE events.
    """

    def __init__(
        self,
        store: ExperimentStore,
        settings: Settings | None = None,
        llm_client: LLMClient | None = None,
        sandbox: Any | None = None,
        workspace_manager: WorkspaceManager | None = None,
    ) -> None:
        self.store = store
        self.settings = settings or get_settings()
        self.llm_client = llm_client or LLMClient(self.settings)
        self.sandbox = sandbox or make_sandbox(self.settings)
        self.workspaces = workspace_manager or WorkspaceManager(self.settings)
        self.build_manager = BuildManager()
        self.exporter = Exporter(self.settings.artifacts_dir)
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="migration")
        self._tasks: dict[str, list[asyncio.Task]] = {}
        self._monitors: list[asyncio.Task] = []

    async def start(self, config: ExperimentConfig) -> None:
        eid = config.experiment_id
        self.store.set_overall_status(eid, ExperimentStatus.PREPARING)
        tasks: list[asyncio.Task] = []
        for target in config.targets:
            loop = asyncio.get_running_loop()
            task = loop.run_in_executor(
                self._executor,
                self._run_target,
                config,
                target,
            )
            tasks.append(asyncio.ensure_future(task))
        self._tasks[eid] = tasks
        self._monitors.append(asyncio.create_task(self._monitor(eid)))

    def cancel(self, experiment_id: str) -> None:
        for task in self._tasks.get(experiment_id, []):
            task.cancel()

    def shutdown(self) -> None:
        for tasks in self._tasks.values():
            for task in tasks:
                task.cancel()
        for monitor in self._monitors:
            monitor.cancel()

    def _cancelled(self, eid: str) -> bool:
        return self.store.is_cancel_requested(eid)

    def _emit(
        self,
        result: ExperimentResult,
        phase: str,
        status: ExperimentStatus,
        progress: float,
        message: str,
    ) -> None:
        result.status = status
        result.progress = progress
        result.logs.append(LogEntry(phase=phase, message=message, timestamp=utcnow()))
        self.store.save_result(result)
        self.store.emit_event(
            SSEEvent(
                experiment_id=result.experiment_id,
                target=result.target,
                phase=phase,
                status=status,
                progress=progress,
                message=message,
                timestamp=utcnow(),
            )
        )

    def _binary_path(self, workspace: Path, target: str) -> Path:
        if target == "rust":
            return workspace / "target" / "release" / "migrated_component"
        if target == "go":
            return workspace / "bin" / "migrated"
        return workspace / "migrated"

    def _baseline_module(self, config: ExperimentConfig, original: Path) -> Path | None:
        for item in config.scope:
            p = original / item.path
            if p.is_file() and p.suffix == ".py":
                return p
        candidates = sorted(original.rglob("*.py"))
        for c in candidates:
            if any(contract.name in c.read_text(encoding="utf-8", errors="replace") for contract in config.interface_contracts):
                return c
        return candidates[0] if candidates else None

    def _run_target(self, config: ExperimentConfig, target_spec: TargetSpec) -> ExperimentResult:
        eid = config.experiment_id
        target = str(target_spec.language)
        result = self.store.get_result(eid, target) or ExperimentResult(experiment_id=eid, target=target)
        result.started_at = utcnow()
        result.generated_files = []
        result.errors = []
        workspace: Path | None = None
        try:
            if self._cancelled(eid):
                self._emit(result, "cancelled", ExperimentStatus.CANCELLED, 0.0, "cancelled before start")
                return result

            self._emit(result, "preparing", ExperimentStatus.PREPARING, 0.05, "creating isolated workspace")
            original = self.workspaces.prepare_source(config.repository_ref)
            original_digest = tree_digest(original)
            workspace = self.workspaces.create(eid, target, config.repository_ref)

            if self._cancelled(eid):
                self._emit(result, "cancelled", ExperimentStatus.CANCELLED, 0.05, "cancelled during prepare")
                return result

            self._emit(result, "generating", ExperimentStatus.GENERATING, 0.15, "building migration context")
            ctx = ContextBuilder().build(config, target_spec, workspace=original)
            files = CodeMigrator(self.llm_client).generate(ctx, deterministic=self.settings.mock_llm)
            interop = generate_interop(ctx, files, offline=True)
            files.extend(interop.files)
            result.generated_files = files
            self._emit(result, "generating", ExperimentStatus.GENERATING, 0.3, f"generated {len(files)} files via {interop.strategy} interop")

            if self._cancelled(eid):
                self._emit(result, "cancelled", ExperimentStatus.CANCELLED, 0.3, "cancelled during generation")
                return result

            deps = self.build_manager.dependency_configs(
                target, config.dependency_mapping.get(target, {}), files
            )
            files.extend(deps)
            result.generated_files = list(files)
            self.build_manager.write_generated_files(workspace, files)
            tests = generate_tests(config, ctx, None if self.settings.mock_llm else self.llm_client)

            if isinstance(self.sandbox, MockSandbox):
                return self._finish_mock(config, target_spec, result, workspace, files, tests, original_digest, original)

            self._emit(result, "building", ExperimentStatus.BUILDING, 0.4, "installing dependencies")
            install_ok, install_log = self.build_manager.install(
                workspace, target, self.sandbox,
                timeout_s=config.constraints.build_timeout_s,
                allow_network=config.constraints.network_install_phase,
            )
            result.logs.append(LogEntry(phase="install", message=install_log[-4000:], timestamp=utcnow()))
            if not install_ok:
                result.errors.append("dependency installation failed")
                return self._finish_failed(result, workspace, eid, target, install_log, files, tests)

            self._emit(result, "building", ExperimentStatus.BUILDING, 0.5, "compiling migrated component")
            build = self.build_manager.build(
                workspace, target, self.sandbox, timeout_s=config.constraints.build_timeout_s
            )
            result.build = build
            tester = FunctionalTester(
                timeout_s=config.constraints.test_timeout_s,
                float_tolerance=config.constraints.float_tolerance,
            )
            binary = self._binary_path(workspace, target)
            baseline = self._baseline_module(config, original)

            def check(current_files: list[GeneratedFile]) -> tuple[bool, str]:
                self.build_manager.write_generated_files(workspace, current_files)
                b = self.build_manager.build(
                    workspace, target, self.sandbox, timeout_s=config.constraints.build_timeout_s
                )
                result.build = b
                log = install_log + "\n" + b.log
                if not b.success or not binary.is_file():
                    return False, log
                v = tester.run(tests, binary, target, baseline_module=baseline)
                log += "\n" + "\n".join(e.error or "" for e in v.output_equivalence if e.error)
                return v.final_status == FinalValidationStatus.PASSED, log

            repair = RepairLoop(
                self.llm_client if not self.settings.mock_llm else None,
                budget=config.constraints.repair_budget,
            )
            outcome = repair.run(ctx, files, check, cancel_check=lambda: self._cancelled(eid))
            result.generated_files = outcome.files
            result.logs.append(LogEntry(phase="repair", message=outcome.final_log[-4000:], timestamp=utcnow()))
            result.validation = tester.run(
                tests, binary, target, baseline_module=baseline
            ) if outcome.final_log else None
            if result.validation is not None:
                result.validation.repair_attempts = outcome.attempts
                result.validation.build_success = result.build.success
                result.validation.build_log = result.build.log
            if self._cancelled(eid):
                self._emit(result, "cancelled", ExperimentStatus.CANCELLED, 0.7, "cancelled during validation")
                return result

            self._emit(result, "validating", ExperimentStatus.VALIDATING, 0.7, "functional equivalence validation")
            if result.validation is None or result.validation.final_status != FinalValidationStatus.PASSED:
                return self._finish_failed(
                    result, workspace, eid, target, outcome.final_log,
                    outcome.files, tests, validation=result.validation,
                )

            self._emit(result, "benchmarking", ExperimentStatus.BENCHMARKING, 0.85, "running measured benchmarks")
            result.benchmarks = BenchmarkRunner(synthetic=False).benchmark(
                target, binary, tests,
                iterations=config.constraints.benchmark_iterations,
                warmup_iterations=config.constraints.benchmark_warmup_iterations,
                timeout_s=config.constraints.benchmark_timeout_s,
            )
            return self._finalize(
                config, result, workspace, outcome.files, tests,
                original_digest, original, ExperimentStatus.COMPLETED,
            )
        except Exception as exc:
            result.errors.append(f"{type(exc).__name__}: {exc}")
            result.logs.append(LogEntry(phase="error", message=str(exc), timestamp=utcnow()))
            return self._finish_failed(result, workspace, eid, target, str(exc), result.generated_files, [])
        finally:
            if workspace is not None:
                self.workspaces.cleanup_target(eid, target)

    def _finish_mock(
        self,
        config: ExperimentConfig,
        target_spec: TargetSpec,
        result: ExperimentResult,
        workspace: Path,
        files: list[GeneratedFile],
        tests: list[TestCaseSpec],
        original_digest: dict[str, str],
        original: Path,
    ) -> ExperimentResult:
        target = str(target_spec.language)
        now = utcnow()
        result.build = result.build.model_copy(update={
            "success": True, "log": "[mock] sandbox; no build executed",
        })
        result.validation = ValidationResult(
            target=target, build_success=True, build_log="[mock] sandbox; validation synthetic",
            tests_total=len(tests), tests_passed=len(tests), tests_failed=0,
            repair_attempts=0, final_status=FinalValidationStatus.PASSED,
            errors=["MOCK_SANDBOX=true: synthetic validation, no target binary executed"],
        )
        result.benchmarks = BenchmarkMetrics(
            target=target, execution_time_ms=1.0, cpu_time_ms=0.8,
            peak_memory_mb=8.0, startup_time_ms=2.0,
            iterations=config.constraints.benchmark_iterations,
            warmup_iterations=config.constraints.benchmark_warmup_iterations,
            measured_at=now, notes="SYNTHETIC mock-mode fixture; not a measured benchmark",
            synthetic=True,
        )
        self._emit(result, "building", ExperimentStatus.BUILDING, 0.5, "[mock] build")
        self._emit(result, "validating", ExperimentStatus.VALIDATING, 0.7, "[mock] synthetic validation")
        self._emit(result, "benchmarking", ExperimentStatus.BENCHMARKING, 0.9, "[mock] synthetic metrics")
        return self._finalize(config, result, workspace, files, tests, original_digest, original, ExperimentStatus.COMPLETED)

    def _finish_failed(
        self,
        result: ExperimentResult,
        workspace: Path | None,
        eid: str,
        target: str,
        log: str,
        files: list[GeneratedFile],
        tests: list[TestCaseSpec],
        validation: ValidationResult | None = None,
    ) -> ExperimentResult:
        result.validation = validation or ValidationResult(
            target=target, build_success=result.build.success, build_log=log,
            tests_total=len(tests), tests_passed=0, tests_failed=len(tests),
            errors=[log[-2000:]] if log else ["pipeline failed"],
            final_status=FinalValidationStatus.FAILED,
        )
        if workspace is not None:
            patch = self.workspaces.git_diff(workspace)
            artifacts, _ = self.exporter.export(
                eid, target, files, patch, log, result.validation, result.benchmarks, tests
            )
            result.artifacts = artifacts
            result.git_patch = patch
        result.status = ExperimentStatus.FAILED
        result.finished_at = utcnow()
        self.store.save_result(result)
        self.store.emit_event(
            SSEEvent(
                experiment_id=eid, target=target, phase="failed",
                status=ExperimentStatus.FAILED, progress=result.progress,
                message="target pipeline failed", timestamp=utcnow(),
            )
        )
        self.store.set_overall_status(eid, ExperimentStatus.FAILED)
        return result

    def _finalize(
        self,
        config: ExperimentConfig,
        result: ExperimentResult,
        workspace: Path,
        files: list[GeneratedFile],
        tests: list[TestCaseSpec],
        original_digest: dict[str, str],
        original: Path,
        status: ExperimentStatus,
    ) -> ExperimentResult:
        if tree_digest(original) != original_digest:
            raise RuntimeError("original repository was modified; aborting")
        patch = self.workspaces.git_diff(workspace)
        log = result.build.log + "\n" + "\n".join(e.message for e in result.logs)
        artifacts, _ = self.exporter.export(
            config.experiment_id, result.target, files, patch, log,
            result.validation, result.benchmarks, tests,
        )
        result.artifacts = artifacts
        result.git_patch = patch
        result.status = status
        result.progress = 1.0
        result.finished_at = utcnow()
        self.store.save_result(result)
        self.store.emit_event(
            SSEEvent(
                experiment_id=config.experiment_id, target=result.target,
                phase=status.value, status=status, progress=1.0,
                message=f"target {result.target} {status.value}", timestamp=utcnow(),
            )
        )
        return result

    async def _monitor(self, experiment_id: str) -> None:
        tasks = self._tasks.get(experiment_id, [])
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        try:
            if self._cancelled(experiment_id):
                self.store.set_overall_status(experiment_id, ExperimentStatus.CANCELLED)
                return
            statuses = self.store.get_status_map(experiment_id)
            if any(s == ExperimentStatus.FAILED for s in statuses.values()):
                self.store.set_overall_status(experiment_id, ExperimentStatus.FAILED)
            elif statuses and all(s == ExperimentStatus.COMPLETED for s in statuses.values()):
                self.store.set_overall_status(experiment_id, ExperimentStatus.COMPLETED)
        except Exception:
            return
