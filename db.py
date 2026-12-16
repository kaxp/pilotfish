"""SQLite storage for jobs and for cached results.

Two tables and no ORM. Each operation opens its own connection, which is
cheap for SQLite and keeps every function readable on its own.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from config import settings

QUEUED = "queued"
RUNNING = "running"
NEEDS_HUMAN = "needs_human"
DONE = "done"
ERROR = "error"

TERMINAL = frozenset({DONE, ERROR})

_JSON_COLUMNS = frozenset({"params", "result", "logs"})


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on the way out, and always close it.

    Yields:
        A connection with row access by column name.
    """
    conn = sqlite3.connect(settings.db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init() -> None:
    """Create the tables if they do not exist yet.

    Safe to call on every startup.
    """
    with _db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id          TEXT PRIMARY KEY,
                task        TEXT NOT NULL,
                params      TEXT NOT NULL,
                status      TEXT NOT NULL,
                result      TEXT,
                error       TEXT,
                prompt      TEXT,
                screenshot  TEXT,
                logs        TEXT NOT NULL DEFAULT '[]',
                cached      INTEGER NOT NULL DEFAULT 0,
                created_at  REAL NOT NULL,
                updated_at  REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cache (
                key         TEXT PRIMARY KEY,
                task        TEXT NOT NULL,
                params      TEXT NOT NULL,
                result      TEXT NOT NULL,
                created_at  REAL NOT NULL
            )
            """
        )


def _row_to_job(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Turn a jobs row into a dict with the JSON columns already decoded.

    Args:
        row: A row from ``jobs``, or None.

    Returns:
        The job as a dict, or None when ``row`` is None.
    """
    if row is None:
        return None
    job = dict(row)
    job["params"] = json.loads(job["params"])
    job["result"] = json.loads(job["result"]) if job["result"] else None
    job["logs"] = json.loads(job["logs"] or "[]")
    job["cached"] = bool(job["cached"])
    return job


def create_job(task: str, params: dict[str, Any]) -> str:
    """Insert a queued job.

    Args:
        task: Registered task name.
        params: Task parameters. Stored as canonical JSON so that the cache
            key for two requests with the same params always matches.

    Returns:
        The new job id.
    """
    job_id = "job-" + uuid.uuid4().hex[:12]
    now = time.time()
    with _db() as conn:
        conn.execute(
            "INSERT INTO jobs (id, task, params, status, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, task, json.dumps(params, sort_keys=True), QUEUED, now, now),
        )
    return job_id


def get_job(job_id: str) -> dict[str, Any] | None:
    """Read one job.

    Args:
        job_id: Job identifier.

    Returns:
        The job as a dict, or None when there is no such job.
    """
    with _db() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _row_to_job(row)


def update_job(job_id: str, **fields: Any) -> None:
    """Update columns on a job and stamp its modified time.

    Args:
        job_id: Job identifier.
        **fields: Column names mapped to new values. Columns listed in
            ``_JSON_COLUMNS`` are JSON-encoded when given a dict or list.
    """
    if not fields:
        return
    for name in list(fields):
        value = fields[name]
        if name in _JSON_COLUMNS and value is not None and not isinstance(value, str):
            fields[name] = json.dumps(value)
    fields["updated_at"] = time.time()
    columns = ", ".join(f"{name} = ?" for name in fields)
    values = list(fields.values()) + [job_id]
    with _db() as conn:
        conn.execute(f"UPDATE jobs SET {columns} WHERE id = ?", values)


def append_log(job_id: str, line: str) -> None:
    """Append one line to the job's log.

    The log is what ``GET /jobs/{id}`` returns, so it is the only place a
    finished job explains itself.

    Args:
        job_id: Job identifier.
        line: Text to append. The last 200 lines are kept.
    """
    with _db() as conn:
        row = conn.execute("SELECT logs FROM jobs WHERE id = ?", (job_id,)).fetchone()
        lines = json.loads(row["logs"] or "[]") if row else []
        lines.append(line)
        conn.execute(
            "UPDATE jobs SET logs = ?, updated_at = ? WHERE id = ?",
            (json.dumps(lines[-200:]), time.time(), job_id),
        )


def cache_key(task: str, params: dict[str, Any]) -> str:
    """Build the cache key for a task and its params.

    Args:
        task: Registered task name.
        params: Task parameters.

    Returns:
        A hex sha256 over the task name and the params in canonical form, so
        that key order in the request cannot produce a second entry.
    """
    payload = json.dumps({"task": task, "params": params}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def cache_get(key: str) -> dict[str, Any] | None:
    """Read a cached result.

    Args:
        key: Key from :func:`cache_key`.

    Returns:
        The stored result, or None when nothing is cached under that key.
    """
    with _db() as conn:
        row = conn.execute("SELECT result FROM cache WHERE key = ?", (key,)).fetchone()
    return json.loads(row["result"]) if row else None


def cache_put(key: str, task: str, params: dict[str, Any], result: dict[str, Any]) -> None:
    """Store a result so the same task and params never run twice.

    Args:
        key: Key from :func:`cache_key`.
        task: Registered task name.
        params: Task parameters.
        result: The task's return value.
    """
    with _db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cache (key, task, params, result, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (key, task, json.dumps(params, sort_keys=True), json.dumps(result), time.time()),
        )
