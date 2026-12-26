"""SQLite storage layer.

A tiny thread-local connection helper so request handlers and the background
test runner each get their own connection to the same WAL database.
"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

from .config import settings

_local = threading.local()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:14]}"


def get_conn() -> sqlite3.Connection:
    conn: sqlite3.Connection | None = getattr(_local, "conn", None)
    if conn is None:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(settings.database_path, timeout=20, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=8000")
        _local.conn = conn
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    email         TEXT UNIQUE COLLATE NOCASE,
    phone         TEXT UNIQUE,
    name          TEXT NOT NULL,
    password_hash TEXT,
    provider      TEXT NOT NULL DEFAULT 'password',
    google_sub    TEXT UNIQUE,
    avatar_url    TEXT,
    created_at    TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    user_agent   TEXT,
    ip           TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS projects (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    base_url     TEXT NOT NULL,
    description  TEXT DEFAULT '',
    requirements TEXT DEFAULT '',
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id);

CREATE TABLE IF NOT EXISTS test_cases (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    intent      TEXT DEFAULT '',
    expected    TEXT DEFAULT '',
    steps       TEXT NOT NULL DEFAULT '[]',
    priority    TEXT NOT NULL DEFAULT 'medium',
    status      TEXT NOT NULL DEFAULT 'draft',
    origin      TEXT NOT NULL DEFAULT 'manual',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tests_project ON test_cases(project_id);

CREATE TABLE IF NOT EXISTS runs (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status      TEXT NOT NULL DEFAULT 'queued',
    engine      TEXT NOT NULL DEFAULT 'playwright',
    total       INTEGER NOT NULL DEFAULT 0,
    passed      INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    errored     INTEGER NOT NULL DEFAULT 0,
    skipped     INTEGER NOT NULL DEFAULT 0,
    started_at  TEXT,
    finished_at TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    note        TEXT DEFAULT '',
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id);

CREATE TABLE IF NOT EXISTS results (
    id            TEXT PRIMARY KEY,
    run_id        TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    test_case_id  TEXT,
    title         TEXT NOT NULL,
    status        TEXT NOT NULL,
    duration_ms   INTEGER NOT NULL DEFAULT 0,
    failure_step  INTEGER,
    error_message TEXT DEFAULT '',
    traceback     TEXT DEFAULT '',
    evidence      TEXT NOT NULL DEFAULT '{}',
    root_cause    TEXT DEFAULT '',
    severity      TEXT DEFAULT '',
    screenshot    TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_results_run ON results(run_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id          TEXT PRIMARY KEY,
    user_id     TEXT,
    action      TEXT NOT NULL,
    entity_type TEXT DEFAULT '',
    entity_id   TEXT DEFAULT '',
    detail      TEXT DEFAULT '',
    request_id  TEXT DEFAULT '',
    ip          TEXT DEFAULT '',
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_log(user_id);

CREATE TABLE IF NOT EXISTS error_log (
    id         TEXT PRIMARY KEY,
    request_id TEXT DEFAULT '',
    path       TEXT DEFAULT '',
    method     TEXT DEFAULT '',
    status     INTEGER NOT NULL DEFAULT 500,
    message    TEXT DEFAULT '',
    traceback  TEXT DEFAULT '',
    user_id    TEXT,
    ip         TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def init_db() -> None:
    conn = get_conn()
    conn.executescript(SCHEMA)
    conn.commit()


def query(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    cur = get_conn().execute(sql, tuple(params))
    return [dict(row) for row in cur.fetchall()]


def query_one(sql: str, params: Iterable[Any] = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: Iterable[Any] = ()) -> None:
    conn = get_conn()
    conn.execute(sql, tuple(params))
    conn.commit()


def log_event(
    action: str,
    user_id: str | None = None,
    entity_type: str = "",
    entity_id: str = "",
    detail: str = "",
    request_id: str = "",
    ip: str = "",
) -> None:
    try:
        execute(
            "INSERT INTO audit_log (id, user_id, action, entity_type, entity_id, detail, request_id, ip, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (
                new_id("aud"),
                user_id,
                action,
                entity_type,
                entity_id,
                detail[:2000],
                request_id,
                ip,
                utc_now(),
            ),
        )
    except sqlite3.Error:
        # Logging must never take a request down.
        pass


def log_error(
    message: str,
    tb: str = "",
    request_id: str = "",
    path: str = "",
    method: str = "",
    status: int = 500,
    user_id: str | None = None,
    ip: str = "",
) -> None:
    try:
        execute(
            "INSERT INTO error_log (id, request_id, path, method, status, message, traceback, user_id, ip, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                new_id("err"),
                request_id,
                path,
                method,
                status,
                message[:1200],
                tb[-8000:],
                user_id,
                ip,
                utc_now(),
            ),
        )
    except sqlite3.Error:
        pass
