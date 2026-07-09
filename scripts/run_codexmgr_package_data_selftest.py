#!/usr/bin/env python3
"""Selftest codexmgr schema and migration package data is available."""

from __future__ import annotations

import importlib.resources as resources
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "codexmgr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from codexmgr import db  # noqa: E402


def main() -> int:
    problems: list[str] = []
    package_root = resources.files("codexmgr")
    schema_resource = package_root.joinpath("schema.sql")
    migration_resource = package_root.joinpath("migrations", "001_init.sql")

    if not schema_resource.is_file():
        problems.append("importlib.resources cannot find codexmgr/schema.sql")
    if not migration_resource.is_file():
        problems.append("importlib.resources cannot find codexmgr/migrations/001_init.sql")
    for label, resource in (("schema.sql", schema_resource), ("migrations/001_init.sql", migration_resource)):
        try:
            content = resource.read_text(encoding="utf-8")
        except OSError as exc:
            problems.append(f"{label} is not readable via importlib.resources: {exc}")
            continue
        if "CREATE TABLE" not in content:
            problems.append(f"{label} does not look like a readable SQL schema file")

    if not db.SCHEMA_PATH.is_file():
        problems.append(f"db.SCHEMA_PATH does not exist: {db.SCHEMA_PATH}")
    if not db.MIGRATIONS_DIR.is_dir():
        problems.append(f"db.MIGRATIONS_DIR does not exist: {db.MIGRATIONS_DIR}")
    migration_names = [path.name for path in db.migration_files()]
    if "001_init.sql" not in migration_names:
        problems.append(f"db.migration_files() missing 001_init.sql: {migration_names}")

    pyproject = (BACKEND / "pyproject.toml").read_text(encoding="utf-8")
    for marker in (
        "[build-system]",
        'build-backend = "setuptools.build_meta"',
        "[tool.setuptools.package-data]",
        '"schema.sql"',
        '"migrations/*.sql"',
    ):
        if marker not in pyproject:
            problems.append(f"pyproject.toml missing package-data marker: {marker}")

    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
