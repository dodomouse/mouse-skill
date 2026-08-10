#!/usr/bin/env python3
"""Compare existing single-agent and parallel activation telemetry documents.

This command is read-only.  It never starts work, changes execution policy, or
writes either input document.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _load(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read telemetry {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"telemetry root must be an object: {path}")
    return value


def _required_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"required numeric telemetry metric is missing or invalid: {name}")
    return float(value)


def _metrics(payload: dict[str, Any]) -> dict[str, float | int]:
    execution = payload.get("parallel_execution")
    discovery = payload.get("shared_discovery")
    if not isinstance(execution, dict):
        execution = {}
    if not isinstance(discovery, dict):
        raise ValueError("required telemetry object is missing: shared_discovery")
    if not execution:
        raise ValueError("required telemetry object is missing: parallel_execution")
    peak = execution.get("peak_agents", execution.get("peak_concurrent_agents"))
    return {
        "wall_clock_seconds": _required_number(
            execution.get("wall_clock_seconds"), "parallel_execution.wall_clock_seconds"
        ),
        "agent_count": int(_required_number(peak, "parallel_execution.peak_agents")),
        "repo_scan_count": int(
            _required_number(
                discovery.get("repo_inventory_calls"),
                "shared_discovery.repo_inventory_calls",
            )
            + _required_number(
                discovery.get("full_repo_searches"),
                "shared_discovery.full_repo_searches",
            )
        ),
        "graph_query_count": int(
            _required_number(discovery.get("graph_queries"), "shared_discovery.graph_queries")
        ),
        "files_opened": int(
            _required_number(discovery.get("files_opened"), "shared_discovery.files_opened")
        ),
        "verification_duration_seconds": _required_number(
            payload.get("verification_duration_seconds"), "verification_duration_seconds"
        ),
    }


def _real_codex_verified(payload: dict[str, Any]) -> bool:
    evidence = payload.get("evidence_level")
    return bool(
        isinstance(evidence, dict)
        and evidence.get("real_codex_wall_clock_speedup") == "verified"
    )


def compare(single: dict[str, Any], parallel: dict[str, Any]) -> dict[str, Any]:
    single_metrics = _metrics(single)
    parallel_metrics = _metrics(parallel)
    single_wall = float(single_metrics["wall_clock_seconds"])
    parallel_wall = float(parallel_metrics["wall_clock_seconds"])
    single_key = str(single.get("comparison_key") or "").strip()
    parallel_key = str(parallel.get("comparison_key") or "").strip()
    comparable = bool(
        single_key
        and single_key == parallel_key
        and _real_codex_verified(single)
        and _real_codex_verified(parallel)
    )
    speedup = single_wall / parallel_wall if comparable and parallel_wall > 0 else None
    deltas = {
        key: float(parallel_metrics[key]) - float(single_metrics[key])
        for key in single_metrics
    }
    return {
        "status": "ok",
        "analysis_only": True,
        "single_agent": single_metrics,
        "parallel": parallel_metrics,
        "delta_parallel_minus_single": deltas,
        "wall_clock_speedup": speedup,
        "evidence": {
            "real_codex_ab_verified": comparable,
            "comparison_key_match": bool(single_key and single_key == parallel_key),
            "interpretation": (
                "speedup is emitted only for two explicitly verified real Codex runs "
                "with the same non-empty comparison_key"
            ),
        },
    }


def _markdown(result: dict[str, Any]) -> str:
    single = result["single_agent"]
    parallel = result["parallel"]
    delta = result["delta_parallel_minus_single"]
    rows = [
        "| Metric | Single agent | Parallel | Delta |",
        "|---|---:|---:|---:|",
    ]
    for key in single:
        rows.append(f"| {key} | {single[key]} | {parallel[key]} | {delta[key]} |")
    speedup = result["wall_clock_speedup"]
    rows.extend(
        [
            "",
            f"Wall-clock speedup: {speedup if speedup is not None else 'unavailable'}",
            f"Real Codex A/B verified: {str(result['evidence']['real_codex_ab_verified']).lower()}",
            "",
            "This is read-only analysis of supplied telemetry; it does not alter execution.",
        ]
    )
    return "\n".join(rows) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("single_agent", type=Path, help="single-agent telemetry JSON")
    parser.add_argument("parallel", type=Path, help="parallel telemetry JSON")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args()
    try:
        result = compare(_load(args.single_agent), _load(args.parallel))
    except ValueError as exc:
        parser.error(str(exc))
    if args.format == "markdown":
        print(_markdown(result), end="")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
