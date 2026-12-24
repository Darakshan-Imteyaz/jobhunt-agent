"""SQLite access layer.

A single process-wide connection is used with a re-entrant lock. SQLite in WAL mode
allows the UI to read while a scan writes; writes are serialised by the lock and by
``BEGIN IMMEDIATE`` transactions, which is what makes ingestion safe against
concurrent scan attempts.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 2


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def loads(v: str | None, default: Any = None) -> Any:
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=30)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self._conn.execute("PRAGMA busy_timeout = 30000")
        self._tx_depth = 0
        self.migrate()

    # -- schema -----------------------------------------------------------------
    def migrate(self) -> None:
        with self._lock:
            ver = self._conn.execute("PRAGMA user_version").fetchone()[0]
            if ver < 1:  # fresh database: schema.sql is always the latest schema
                sql = resources.files("jobagent").joinpath("schema.sql").read_text(encoding="utf-8")
                self._conn.executescript(sql)
                self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                return
            if ver < 2:  # v0.3: per-job "matches the user's titles / region / experience" flag
                cols = {r[1] for r in self._conn.execute("PRAGMA table_info(jobs)")}
                if "profile_match" not in cols:
                    self._conn.execute("ALTER TABLE jobs ADD COLUMN profile_match INTEGER")
                if "profile_mismatch" not in cols:
                    self._conn.execute("ALTER TABLE jobs ADD COLUMN profile_mismatch TEXT")
                self._conn.execute("UPDATE jobs SET match_profile_version = NULL")  # force a re-evaluation
                self._conn.execute("PRAGMA user_version = 2")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- basic helpers ------------------------------------------------------------
    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def executemany(self, sql: str, seq) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.executemany(sql, seq)

    def one(self, sql: str, params: tuple | dict = ()) -> dict | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def all(self, sql: str, params: tuple | dict = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def scalar(self, sql: str, params: tuple | dict = ()) -> Any:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
            return row[0] if row else None

    @contextmanager
    def transaction(self, immediate: bool = True) -> Iterator[sqlite3.Connection]:
        """Serialised write transaction. Nested calls join the outer transaction."""
        with self._lock:
            if self._tx_depth:
                self._tx_depth += 1
                try:
                    yield self._conn
                finally:
                    self._tx_depth -= 1
                return
            self._conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            self._tx_depth = 1
            try:
                yield self._conn
            except BaseException:
                self._tx_depth = 0
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._tx_depth = 0
                self._conn.execute("COMMIT")

    def insert(self, table: str, values: dict) -> int:
        cols = ", ".join(values)
        qs = ", ".join("?" for _ in values)
        cur = self.execute(f"INSERT INTO {table} ({cols}) VALUES ({qs})", tuple(values.values()))
        return int(cur.lastrowid)

    def update(self, table: str, row_id: Any, values: dict, key: str = "id") -> None:
        if not values:
            return
        sets = ", ".join(f"{k} = ?" for k in values)
        self.execute(f"UPDATE {table} SET {sets} WHERE {key} = ?", (*values.values(), row_id))

    # -- settings -------------------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        return loads(row["value"], default) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, dumps(value)),
        )

    # -- backup ----------------------------------------------------------------------
    def backup_to(self, dest: Path) -> None:
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self._conn.backup(target)
            finally:
                target.close()
