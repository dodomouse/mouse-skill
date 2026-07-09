"""Compatibility helpers for supported Python runtimes."""

from __future__ import annotations

import sys
from dataclasses import dataclass as _dataclass


def dataclass(*args, **kwargs):
    """Use dataclass slots where available, but keep Python 3.9 usable."""

    if sys.version_info < (3, 10):
        kwargs.pop("slots", None)
    return _dataclass(*args, **kwargs)
