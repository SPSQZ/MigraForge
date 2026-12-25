from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..shared.schemas import (
    ArtifactRef,
    ExperimentConfig,
    ExperimentResult,
    ExperimentStatus,
    SSEEvent,
)
from .models import connect, row_to_dict


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class ExperimentStore:
    """Thread-safe SQLite persistence for experiments, results and SSE events."""

    def __init__(self, db_path: str | Path = "migration_experiment.db") -> None:
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._conn = connect(self.db_path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def create_experiment(self, config: ExperimentConfig) -> None:
        now = utcnow()
        with self._lock:
            self._conn.execute(
                """INSERT OR REPLACE INTO experiments
                   (experiment_id, config_json, overall_status, created_at, updated_at, cancel_requested)
                   VALUES (?, ?, 'queued', ?, ?, 0)""",
                (config.experiment_id, config.model_dump_json(), now, now),
            )
            for target in config.targets:
                result = ExperimentResult(
                    experiment_id=config.experiment_id,
                    target=str(target.language),
                )
                self._conn.execute(
                    """INSERT OR REPLACE INTO target_runs
                       (experiment_id, target, status, progress, result_json)
                       VALUES (?, ?, 'queued', 0.0, ?)""",
                    (config.experiment_id, str(target.language), result.model_dump_json()),
                )
            self._conn.commit()

    def get_config(self, experiment_id: str) -> ExperimentConfig | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT config_json FROM experiments WHERE experiment_id = ?",
                (experiment_id,),
            ).fetchone()
        if row is None:
            return None
        return ExperimentConfig.model_validate_json(row["config_json"])

    def list_experiments(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT experiment_id, overall_status, created_at, updated_at, cancel_requested FROM experiments ORDER BY created_at DESC"
            ).fetchall()
        return [row_to_dict(r) or {} for r in rows]

    def get_overall_status(self, experiment_id: str) -> ExperimentStatus:
        with self._lock:
            row = self._conn.execute(
                "SELECT overall_status FROM experiments WHERE experiment_id = ?",
                (experiment_id,),
            ).fetchone()
        return ExperimentStatus(row["overall_status"]) if row else ExperimentStatus.QUEUED

    def set_overall_status(self, experiment_id: str, status: ExperimentStatus) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE experiments SET overall_status = ?, updated_at = ? WHERE experiment_id = ?",
                (status.value, utcnow(), experiment_id),
            )
            self._conn.commit()

    def request_cancel(self, experiment_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE experiments SET cancel_requested = 1, updated_at = ? WHERE experiment_id = ?",
                (utcnow(), experiment_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def is_cancel_requested(self, experiment_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT cancel_requested FROM experiments WHERE experiment_id = ?",
                (experiment_id,),
            ).fetchone()
        return bool(row and row["cancel_requested"])

    def save_result(self, result: ExperimentResult) -> None:
        with self._lock:
            self._conn.execute(
                """INSERT OR REPLACE INTO target_runs
                   (experiment_id, target, status, progress, result_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    result.experiment_id,
                    result.target,
                    result.status.value,
                    result.progress,
                    result.model_dump_json(),
                ),
            )
            for artifact in result.artifacts:
                self._conn.execute(
                    """INSERT OR REPLACE INTO artifacts
                       (experiment_id, target, name, kind, path, size_bytes, media_type)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        result.experiment_id,
                        result.target,
                        artifact.name,
                        artifact.kind.value,
                        artifact.path,
                        artifact.size_bytes,
                        artifact.media_type,
                    ),
                )
            self._conn.execute(
                "UPDATE experiments SET updated_at = ? WHERE experiment_id = ?",
                (utcnow(), result.experiment_id),
            )
            self._conn.commit()

    def get_result(self, experiment_id: str, target: str) -> ExperimentResult | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT result_json FROM target_runs WHERE experiment_id = ? AND target = ?",
                (experiment_id, target),
            ).fetchone()
        return ExperimentResult.model_validate_json(row["result_json"]) if row else None

    def get_results(self, experiment_id: str) -> list[ExperimentResult]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT result_json FROM target_runs WHERE experiment_id = ? ORDER BY target",
                (experiment_id,),
            ).fetchall()
        return [ExperimentResult.model_validate_json(r["result_json"]) for r in rows]

    def get_status_map(self, experiment_id: str) -> dict[str, ExperimentStatus]:
        return {r.target: r.status for r in self.get_results(experiment_id)}

    def get_artifacts(self, experiment_id: str) -> list[ArtifactRef]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT name, kind, path, size_bytes, media_type FROM artifacts WHERE experiment_id = ? ORDER BY target, name",
                (experiment_id,),
            ).fetchall()
        return [ArtifactRef(**dict(r)) for r in rows]

    def emit_event(self, event: SSEEvent) -> int:
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO events (experiment_id, target, phase, status, progress, message, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.experiment_id,
                    event.target,
                    event.phase,
                    event.status.value,
                    event.progress,
                    event.message,
                    event.timestamp,
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_events(self, experiment_id: str, after_id: int = 0) -> list[SSEEvent]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, experiment_id, target, phase, status, progress, message, timestamp FROM events WHERE experiment_id = ? AND id > ? ORDER BY id",
                (experiment_id, after_id),
            ).fetchall()
        return [
            SSEEvent(
                experiment_id=r["experiment_id"],
                target=r["target"],
                phase=r["phase"],
                status=ExperimentStatus(r["status"]),
                progress=r["progress"],
                message=r["message"],
                timestamp=r["timestamp"],
            )
            for r in rows
        ]

    def last_event_id(self, experiment_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(id), 0) AS mid FROM events WHERE experiment_id = ?",
                (experiment_id,),
            ).fetchone()
        return int(row["mid"])
