"""SQLite connection + migrations. WAL mode, foreign keys on, one connection
per thread via a small pool handled by the repository.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from app import config
from app.core.logging import get_logger
from app.database.models import MIGRATIONS

log = get_logger("db")

_local = threading.local()


def _connect() -> sqlite3.Connection:
    path = Path(config.DATABASE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def get_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _connect()
        _local.conn = conn
    return conn


@contextmanager
def transaction():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def current_version(conn: sqlite3.Connection) -> int:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    row = conn.execute("SELECT MAX(version) AS v FROM migrations").fetchone()
    return int(row["v"]) if row and row["v"] is not None else 0


def migrate(db_path: str | None = None) -> int:
    """Apply pending migrations. Returns the resulting schema version."""
    if db_path is not None:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
    else:
        conn = get_conn()
    try:
        version = current_version(conn)
        for target, statements in sorted(MIGRATIONS):
            if target <= version:
                continue
            for stmt in statements:
                conn.execute(stmt)
            conn.execute(
                "INSERT INTO migrations (version, applied_at) VALUES (?, datetime('now'))",
                (target,),
            )
            conn.commit()
            version = target
            log.info("migration applied", extra={"extra": {"version": target}})
        return version
    finally:
        if db_path is not None:
            conn.close()


def reset_for_tests(db_path: str) -> None:
    """Test helper: wipe and re-create a fresh DB file."""
    if os.path.exists(db_path):
        os.remove(db_path)
    for suffix in ("-wal", "-shm"):
        p = db_path + suffix
        if os.path.exists(p):
            os.remove(p)
    migrate(db_path)
