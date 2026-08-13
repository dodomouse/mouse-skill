#!/usr/bin/env python3
"""Render the Wizard final Host-local system-time line."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import sys


SYSTEM_TIME_PREFIX = "系统时间："


def format_system_time(value: datetime) -> str:
    """Format an aware local datetime with a colon-delimited UTC offset."""

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("system time must be timezone-aware")
    raw = value.replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S %z")
    if len(raw) < 5:
        raise ValueError("system time has no UTC offset")
    return raw[:-2] + ":" + raw[-2:]


def current_system_time(
    clock: Callable[[], datetime] | None = None,
) -> str:
    """Sample the Host local clock at call time without inventing a fallback."""

    try:
        value = clock() if clock is not None else datetime.now().astimezone()
        return format_system_time(value)
    except Exception:
        return "unavailable"


def append_system_time_line(
    report: str,
    *,
    clock: Callable[[], datetime] | None = None,
) -> str:
    """Return a report whose final visible line is the freshly sampled time."""

    body = report.rstrip()
    final_line = SYSTEM_TIME_PREFIX + current_system_time(clock)
    return f"{body}\n\n{final_line}" if body else final_line


def main() -> int:
    sys.stdout.write(append_system_time_line(sys.stdin.read()) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
