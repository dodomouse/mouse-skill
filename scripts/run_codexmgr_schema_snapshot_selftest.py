#!/usr/bin/env python3
"""Selftest codexmgr schema snapshot matches migration-built SQLite schema."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr.db import SCHEMA_PATH, connection  # noqa: E402


SCHEMA_TYPES = ("table", "index", "trigger", "view")
SchemaItem = tuple[str, str, str, str]
SchemaKey = tuple[str, str, str]


def normalize_sql(sql: str | None) -> str:
    if not sql:
        return ""
    normalized = re.sub(r"\s+", " ", sql.strip().rstrip(";"))
    return normalized.lower()


def schema_snapshot(conn: sqlite3.Connection) -> list[SchemaItem]:
    rows = conn.execute(
        """
        SELECT type, name, tbl_name, sql
        FROM sqlite_master
        WHERE type IN ('table', 'index', 'trigger', 'view')
          AND name NOT LIKE 'sqlite_autoindex_%'
        ORDER BY type, name
        """
    ).fetchall()
    return [
        (
            str(row[0]),
            str(row[1]),
            str(row[2]),
            normalize_sql(row[3]),
        )
        for row in rows
    ]


def schema_object_key(item: SchemaItem) -> SchemaKey:
    return item[0], item[1], item[2]


def format_schema_key(key: SchemaKey) -> str:
    object_type, name, table = key
    return f"{object_type}/{name} table={table}"


def bounded_keys(keys: list[SchemaKey], *, limit: int = 12) -> list[str]:
    values = [format_schema_key(key) for key in keys[:limit]]
    if len(keys) > limit:
        values.append(f"... {len(keys) - limit} more")
    return values


def main() -> int:
    problems: list[str] = []
    if not SCHEMA_PATH.exists():
        problems.append(f"schema snapshot missing: {SCHEMA_PATH}")
    with tempfile.TemporaryDirectory(prefix="codexmgr-schema-snapshot-") as raw:
        migration_db = Path(raw) / "migration.sqlite3"
        snapshot_db = Path(raw) / "snapshot.sqlite3"
        with connection(migration_db, init=True) as migration_conn:
            migration_schema = schema_snapshot(migration_conn)
        with closing(sqlite3.connect(snapshot_db)) as snapshot_conn:
            snapshot_conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            snapshot_schema = schema_snapshot(snapshot_conn)
        if migration_schema != snapshot_schema:
            migration_by_key = {schema_object_key(item): item for item in migration_schema}
            snapshot_by_key = {schema_object_key(item): item for item in snapshot_schema}
            migration_keys = set(migration_by_key)
            snapshot_keys = set(snapshot_by_key)
            only_migrations = sorted(migration_keys - snapshot_keys)
            only_snapshot = sorted(snapshot_keys - migration_keys)
            changed_sql = sorted(
                key
                for key in migration_keys & snapshot_keys
                if migration_by_key[key][3] != snapshot_by_key[key][3]
            )
            problems.append(
                "schema.sql snapshot differs from migration-built schema: "
                "migration changed schema; update codexmgr/backend/codexmgr/schema.sql snapshot; "
                f"only_migrations_count={len(only_migrations)}; "
                f"only_snapshot_count={len(only_snapshot)}; "
                f"changed_sql_count={len(changed_sql)}; "
                f"only_migrations={bounded_keys(only_migrations)}; "
                f"only_snapshot={bounded_keys(only_snapshot)}; "
                f"changed_sql={bounded_keys(changed_sql)}"
            )

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
