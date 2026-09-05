#!/usr/bin/env python3
"""Compatibility entry for the canonical external Provider manager.

The installation implementation lives behind :mod:`provider_manager`.  This
module intentionally contains no download, identity, transaction, rollback or
receipt logic.  Its dynamic exports keep the established Python compatibility
surface available for one migration cycle while forwarding patched test
anchors to the canonical static legacy-provider adapter.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

_SCRIPT_DIRECTORY = str(Path(__file__).resolve().parent)
if _SCRIPT_DIRECTORY not in sys.path:
    sys.path.insert(0, _SCRIPT_DIRECTORY)
import provider_manager as _provider_manager


_CANONICAL_ADAPTER = _provider_manager.legacy_adapter_module()
_COMPATIBILITY_EXPORTS = _provider_manager.legacy_facade_exports()
globals().update(_COMPATIBILITY_EXPORTS)


class _CompatibilityFacade(types.ModuleType):
    """Forward compatibility monkey-patches to the canonical adapter module."""

    def __setattr__(self, name: str, value: Any) -> None:
        if name in _COMPATIBILITY_EXPORTS:
            _provider_manager.legacy_facade_setattr(name, value)
        super().__setattr__(name, value)


sys.modules[__name__].__class__ = _CompatibilityFacade


def main(argv: list[str] | None = None) -> int:
    """Translate the historical command line through Provider Manager."""

    return _provider_manager.legacy_cli_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
