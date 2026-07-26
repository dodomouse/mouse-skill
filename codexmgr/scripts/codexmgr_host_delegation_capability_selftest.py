#!/usr/bin/env python3
"""生产 Host Delegation 信任边界自测。"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = ROOT / "codexmgr" / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from codexmgr.services import runtime_db  # noqa: E402
from codexmgr.services.host_delegation_adapter import (  # noqa: E402
    HostDelegationAdapter,
    HostDelegationUnavailableError,
)
from codexmgr.services.host_delegation_capability import (  # noqa: E402
    HostDelegationAuthority,
    HostDelegationCapabilityError,
)


def expect_error(callable_value, error_type: type[BaseException], message: str) -> None:
    try:
        callable_value()
    except error_type:
        return
    raise AssertionError(message)


def main() -> int:
    expect_error(
        HostDelegationAuthority,
        HostDelegationCapabilityError,
        "application code must not construct HostDelegationAuthority",
    )
    expect_error(
        HostDelegationAdapter,
        HostDelegationUnavailableError,
        "application code must not construct HostDelegationAdapter",
    )
    availability = HostDelegationAdapter.availability()
    assert availability["available"] is False, availability
    assert availability["status"] == "blocked", availability
    expect_error(
        HostDelegationAdapter.from_current_host,
        HostDelegationUnavailableError,
        "missing native Host capability must block the production adapter",
    )

    with tempfile.TemporaryDirectory(prefix="codexmgr-host-capability-") as raw:
        database = str(Path(raw) / "runtime.sqlite3")
        process = runtime_db.register_process(
            database_path=database,
            role="worker",
            habit_enabled=True,
            habit_mode="ultra",
            cwd=str(ROOT),
        )
        run = runtime_db.create_habit_run(
            database_path=database,
            process_id=process["process_id"],
            mode="ultra",
            real_parallel_required=True,
        )
        agents: list[dict[str, object]] = []
        for index in (1, 2):
            agent = runtime_db.add_habit_agent(
                database_path=database,
                habit_run_id=run["habit_run_id"],
                role="worker",
                runtime_agent_id=f"cli-runtime-{index}",
                assignment_id=f"cli-assignment-{index}",
                work_unit_id=f"cli-unit-{index}",
                owned_paths=[f"src/cli-{index}"],
                dependencies=[],
                status="running",
                evidence={
                    "host_assignment_verified": True,
                    "host_result_verified": True,
                },
            )
            agents.append(agent)
        for index, agent in enumerate(agents, start=1):
            completed = runtime_db.complete_habit_agent(
                database_path=database,
                habit_agent_id=str(agent["habit_agent_id"]),
                result_reference=f"artifact://cli-result-{index}",
                evidence={
                    "host_assignment_verified": True,
                    "host_result_verified": True,
                },
            )
        assert completed["delegation_status"] == "blocked", completed
        assert any(
            "host assignment" in problem
            or "host worker result" in problem
            for problem in completed["agent_evidence_problems"]
        ), completed

    print(
        json.dumps(
            {
                "status": "pass",
                "checks": [
                    "authority_not_publicly_constructible",
                    "production_adapter_default_blocked",
                    "native_host_binding_required",
                    "caller_evidence_cannot_forge_authority",
                    "cli_observation_cannot_satisfy_real_parallel",
                ],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
