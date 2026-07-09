"""SQLite connection helpers for Codex Manager."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


SQLITE_BUSY_TIMEOUT_MS = 30000
SCHEMA_VERSION = "codexmgr.v1"
PACKAGE_DIR = Path(__file__).resolve().parent
# Snapshot used by schema drift selftests; runtime initialization applies migrations.
SCHEMA_PATH = PACKAGE_DIR / "schema.sql"
MIGRATIONS_DIR = PACKAGE_DIR / "migrations"
MIGRATION_KEY_PREFIX = "migration:"
SCHEMA_META_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
)
"""


def apply_pragmas(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys=ON")


def connect_database(database: Path, *, init: bool = True) -> sqlite3.Connection:
    database.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(database, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        apply_pragmas(conn)
        if init:
            init_database(conn)
    except Exception:
        conn.close()
        raise
    return conn


@contextmanager
def connection(database: Path, *, init: bool = True) -> Iterator[sqlite3.Connection]:
    conn = connect_database(database, init=init)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def immediate_transaction(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except Exception:
        conn.rollback()
        raise
    else:
        conn.commit()


def init_database(conn: sqlite3.Connection) -> None:
    ensure_schema_meta(conn)
    for migration in migration_files():
        apply_migration(conn, migration)
    record_schema_version(conn)


def ensure_schema_meta(conn: sqlite3.Connection) -> None:
    conn.execute(SCHEMA_META_SQL)


def migration_files() -> list[Path]:
    if not MIGRATIONS_DIR.exists():
        return []
    return sorted(
        (path for path in MIGRATIONS_DIR.iterdir() if path.is_file() and path.suffix == ".sql"),
        key=lambda path: path.name,
    )


def migration_key(filename: str) -> str:
    return f"{MIGRATION_KEY_PREFIX}{filename}"


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def apply_migration(conn: sqlite3.Connection, migration: Path) -> None:
    key = migration_key(migration.name)
    if conn.execute("SELECT 1 FROM schema_meta WHERE key=?", (key,)).fetchone() is not None:
        return
    script = migration.read_text(encoding="utf-8").strip()
    if not script:
        return
    wrapped = f"""
BEGIN IMMEDIATE;
{script}
INSERT INTO schema_meta(key, value, updated_at)
VALUES ({_sql_literal(key)}, 'applied', datetime('now'))
ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at;
COMMIT;
"""
    try:
        conn.executescript(wrapped)
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def record_schema_version(conn: sqlite3.Connection) -> None:
    timestamp = conn.execute("SELECT datetime('now')").fetchone()[0]
    for key in ("schema_version", "version"):
        conn.execute(
            """
            INSERT INTO schema_meta(key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
            """,
            (key, SCHEMA_VERSION, timestamp),
        )


def init_database_path(database: Path) -> None:
    with connection(database, init=True):
        pass
