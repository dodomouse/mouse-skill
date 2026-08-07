#!/usr/bin/env python3
"""Repository wrapper for the installable canonical Wizard activation parser."""

from __future__ import annotations

import importlib.util
from pathlib import Path


_CANONICAL_PARSER = (
    Path(__file__).resolve().parents[1]
    / "wuyong-task-wizard"
    / "scripts"
    / "parse_task_wizard_activation.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "wuyong_task_wizard_activation_parser",
    _CANONICAL_PARSER,
)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"cannot load canonical activation parser: {_CANONICAL_PARSER}")
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)

tokenize_activation = _MODULE.tokenize_activation
parse_activation_tokens = _MODULE.parse_activation_tokens
parse_activation_text = _MODULE.parse_activation_text
main = _MODULE.main


if __name__ == "__main__":
    raise SystemExit(main())
