"""SQLite persistence for M3 runs, trace detail, and progress events."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .handoff_schemas import ProgressEvent, StoredRunResult


class HandoffStore:
    def __init__(self, db_path: str | Path = "migration_runs.db") -> None:
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    scope_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result_json TEXT,
                    detail_json TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_run ON events(id, run_id);
                """
            )

    def create_run(self, run_id: str, scope_id: str, source: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runs (run_id, scope_id, source, status) VALUES (?, ?, ?, 'running')",
                (run_id, scope_id, source),
            )

    def set_status(self, run_id: str, status: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE runs SET status = ? WHERE run_id = ?", (status, run_id))

    def save_run(self, result: StoredRunResult, detail: dict[str, Any], status: str = "completed") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE runs SET status = ?, result_json = ?, detail_json = ? WHERE run_id = ?",
                (status, result.model_dump_json(), json.dumps(detail), result.run_id),
            )

    def get_result(self, run_id: str) -> StoredRunResult | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT result_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return StoredRunResult.model_validate_json(row["result_json"]) if row and row["result_json"] else None

    def get_detail(self, run_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT detail_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return json.loads(row["detail_json"]) if row and row["detail_json"] else None

    def get_status(self, run_id: str) -> str | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT status FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return row["status"] if row else None

    def emit_event(self, event: ProgressEvent) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO events (run_id, payload_json) VALUES (?, ?)",
                (event.run_id, event.model_dump_json()),
            )

    def get_events(self, run_id: str, after_id: int = 0) -> list[tuple[int, ProgressEvent]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, payload_json FROM events WHERE run_id = ? AND id > ? ORDER BY id",
                (run_id, after_id),
            ).fetchall()
        return [(int(row["id"]), ProgressEvent.model_validate_json(row["payload_json"])) for row in rows]

    def list_runs(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT run_id, scope_id, source, status, created_at FROM runs ORDER BY created_at DESC").fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        return None
