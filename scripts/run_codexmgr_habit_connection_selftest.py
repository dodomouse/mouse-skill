#!/usr/bin/env python3
"""Compatibility entry for the retired CodexMgr fixed-target contract."""

from __future__ import annotations

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "codexmgr" / "scripts"))

from codexmgr_delegation_contract_selftest import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
