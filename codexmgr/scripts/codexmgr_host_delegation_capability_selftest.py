#!/usr/bin/env python3
"""生产 Host Delegation 信任边界自测。"""

from __future__ import annotations

import copy
import gc
import json
import os
import pickle
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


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
    consume_direct_activation_capability,
    probe_current_host_delegation,
    verify_current_host_activation,
)
from codexmgr.services import host_delegation_capability as capability_module  # noqa: E402


def expect_error(callable_value, error_type: type[BaseException], message: str) -> None:
    try:
        callable_value()
    except error_type:
        return
    raise AssertionError(message)


def main() -> int:
    scope_digest = "sha256:" + "a" * 64
    decision_digest = "sha256:" + "b" * 64
    with patch.object(
        capability_module.importlib,
        "import_module",
        side_effect=ImportError("native provider absent"),
    ):
        absent_probe = probe_current_host_delegation()
    assert absent_probe == {
        "status": "unknown",
        "source": "native-provider-not-installed",
    }, absent_probe

    binding = object()
    provider = SimpleNamespace(current_binding=lambda: binding)
    with (
        patch.object(capability_module.importlib, "import_module", return_value=provider),
        patch.object(capability_module, "_validate_native_host_binding", return_value=None),
    ):
        available_probe = probe_current_host_delegation()
    assert available_probe == {
        "status": "available",
        "source": "validated-native-current-binding",
    }, available_probe

    with (
        patch.object(capability_module.importlib, "import_module", return_value=provider),
        patch.object(
            capability_module,
            "_validate_native_host_binding",
            side_effect=HostDelegationCapabilityError("invalid native binding"),
        ),
    ):
        rejected_probe = probe_current_host_delegation()
    assert rejected_probe == {
        "status": "unavailable",
        "source": "rejected-native-binding",
    }, rejected_probe

    direct_activation_arguments = {
        "assignment_id": "direct-assignment-1",
        "scope_kernel_digest": scope_digest,
        "decision_digest": decision_digest,
        "runtime_agent_id": "native-runtime-1",
        "read_scope": ["wuyong-task-wizard"],
        "write_scope": [],
        "started_at": "2026-08-10T08:00:00+00:00",
        "finished_at": "2026-08-10T08:00:02+00:00",
        "result_reference": "host-result:native-runtime-1",
        "result_status": "completed",
        "host_assignment_attestation": {"caller": "cannot-forge-native-attestation"},
        "host_result_attestation": {"caller": "cannot-forge-native-attestation"},
    }
    with patch.object(
        capability_module.importlib,
        "import_module",
        side_effect=ImportError("native provider absent"),
    ):
        expect_error(
            lambda: verify_current_host_activation(**direct_activation_arguments),
            HostDelegationCapabilityError,
            "caller mappings must not verify without the native Host provider",
        )
    with patch.object(
        capability_module.importlib,
        "import_module",
        return_value=SimpleNamespace(current_binding=lambda: object()),
    ):
        expect_error(
            lambda: verify_current_host_activation(**direct_activation_arguments),
            HostDelegationCapabilityError,
            "a non-native current binding must not verify activation",
        )

    native_activation_test = {
        "status": "skip",
        "reason": (
            "the current selftest process has no real native assignment/result "
            "attestations; mocks are contract tests and cannot claim native verification"
        ),
    }

    expect_error(
        lambda: consume_direct_activation_capability(
            {"status": "verified", "activation_verified": True}
        ),
        HostDelegationCapabilityError,
        "caller mappings must not satisfy the Direct activation boundary",
    )
    # Contract-only construction exercises binding, opacity and one-shot
    # semantics.  It is not native Host evidence and must never be reported as
    # such.
    class ContractBinding:
        def __init__(self) -> None:
            self.consumed: list[str] = []

        def consume_assignment_attestation(self, attestation, values) -> bool:
            self.consumed.append("assignment")
            return attestation == values

        def consume_result_attestation(self, attestation, values) -> bool:
            self.consumed.append("result")
            return attestation == values

    assignment_attestation = {
        "assignment_id": "contract-assignment-1",
        "scope_kernel_digest": scope_digest,
        "decision_digest": decision_digest,
        "runtime_agent_id": "contract-runtime-1",
        "spawn_call_id": None,
        "read_scope": ["wuyong-task-wizard"],
        "write_scope": [],
        "started_at": "2026-08-10T08:00:00+00:00",
    }
    result_attestation = {
        "assignment_id": "contract-assignment-1",
        "scope_kernel_digest": scope_digest,
        "decision_digest": decision_digest,
        "runtime_agent_id": "contract-runtime-1",
        "spawn_call_id": None,
        "result_reference": "contract-result:1",
        "status": "completed",
        "finished_at": "2026-08-10T08:00:02+00:00",
    }
    contract_binding = ContractBinding()
    contract_authority = object.__new__(HostDelegationAuthority)
    contract_authority._pid = os.getpid()
    contract_authority._lock = threading.Lock()
    contract_authority._records = {}
    contract_authority._host_binding = contract_binding
    direct_capability = contract_authority._verify_direct_activation(
        assignment_id="contract-assignment-1",
        scope_kernel_digest=scope_digest,
        decision_digest=decision_digest,
        runtime_agent_id="contract-runtime-1",
        spawn_call_id=None,
        read_scope=["wuyong-task-wizard"],
        write_scope=[],
        started_at="2026-08-10T08:00:00+00:00",
        finished_at="2026-08-10T08:00:02+00:00",
        result_reference="contract-result:1",
        result_status="completed",
        host_assignment_attestation=assignment_attestation,
        host_result_attestation=result_attestation,
    )
    assert contract_binding.consumed == ["assignment", "result"]
    del contract_authority
    gc.collect()
    expect_error(
        lambda: copy.copy(direct_capability),
        TypeError,
        "Direct activation capability must not be copyable",
    )
    expect_error(
        lambda: copy.deepcopy(direct_capability),
        TypeError,
        "Direct activation capability must not be deep-copyable",
    )
    expect_error(
        lambda: pickle.dumps(direct_capability),
        TypeError,
        "Direct activation capability must not be serializable",
    )
    contract_projection = consume_direct_activation_capability(direct_capability)
    assert contract_projection["assignment_id"] == "contract-assignment-1"
    assert contract_projection["scope_kernel_digest"] == scope_digest
    assert contract_projection["decision_digest"] == decision_digest
    expect_error(
        lambda: consume_direct_activation_capability(direct_capability),
        HostDelegationCapabilityError,
        "Direct activation capability must be single-use",
    )

    invalid_digest_authority = object.__new__(HostDelegationAuthority)
    invalid_digest_authority._pid = os.getpid()
    invalid_digest_authority._lock = threading.Lock()
    invalid_digest_authority._records = {}
    invalid_digest_authority._host_binding = ContractBinding()
    expect_error(
        lambda: invalid_digest_authority._verify_direct_activation(
            assignment_id="contract-assignment-invalid-digest",
            scope_kernel_digest="sha256:not-canonical",
            decision_digest=decision_digest,
            runtime_agent_id="contract-runtime-invalid-digest",
            spawn_call_id=None,
            read_scope=["wuyong-task-wizard"],
            write_scope=[],
            started_at="2026-08-10T08:00:00+00:00",
            finished_at="2026-08-10T08:00:02+00:00",
            result_reference="contract-result:invalid-digest",
            result_status="completed",
            host_assignment_attestation={},
            host_result_attestation={},
        ),
        HostDelegationCapabilityError,
        "non-canonical scope digest must be rejected",
    )

    mismatch_binding = ContractBinding()
    mismatch_authority = object.__new__(HostDelegationAuthority)
    mismatch_authority._pid = os.getpid()
    mismatch_authority._lock = threading.Lock()
    mismatch_authority._records = {}
    mismatch_authority._host_binding = mismatch_binding
    mismatched_result = dict(result_attestation)
    mismatched_result["decision_digest"] = "sha256:" + "c" * 64
    expect_error(
        lambda: mismatch_authority._verify_direct_activation(
            assignment_id="contract-assignment-1",
            scope_kernel_digest=scope_digest,
            decision_digest=decision_digest,
            runtime_agent_id="contract-runtime-1",
            spawn_call_id=None,
            read_scope=["wuyong-task-wizard"],
            write_scope=[],
            started_at="2026-08-10T08:00:00+00:00",
            finished_at="2026-08-10T08:00:02+00:00",
            result_reference="contract-result:1",
            result_status="completed",
            host_assignment_attestation=assignment_attestation,
            host_result_attestation=mismatched_result,
        ),
        HostDelegationCapabilityError,
        "result decision digest mismatch must fail closed",
    )
    assert mismatch_binding.consumed == ["assignment", "result"]

    identity_binding = ContractBinding()
    identity_authority = object.__new__(HostDelegationAuthority)
    identity_authority._pid = os.getpid()
    identity_authority._lock = threading.Lock()
    identity_authority._records = {}
    identity_authority._host_binding = identity_binding
    mismatched_identity_result = dict(result_attestation)
    mismatched_identity_result["runtime_agent_id"] = "another-runtime"
    expect_error(
        lambda: identity_authority._verify_direct_activation(
            assignment_id="contract-assignment-1",
            scope_kernel_digest=scope_digest,
            decision_digest=decision_digest,
            runtime_agent_id="contract-runtime-1",
            spawn_call_id=None,
            read_scope=["wuyong-task-wizard"],
            write_scope=[],
            started_at="2026-08-10T08:00:00+00:00",
            finished_at="2026-08-10T08:00:02+00:00",
            result_reference="contract-result:1",
            result_status="completed",
            host_assignment_attestation=assignment_attestation,
            host_result_attestation=mismatched_identity_result,
        ),
        HostDelegationCapabilityError,
        "result runtime identity mismatch must fail closed",
    )
    assert identity_binding.consumed == ["assignment", "result"]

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
                    "read_only_native_host_probe",
                    "invalid_native_binding_rejected",
                    "caller_evidence_cannot_forge_authority",
                    "cli_observation_cannot_satisfy_real_parallel",
                    "caller_mapping_cannot_verify_direct_activation",
                    "direct_activation_requires_native_current_binding",
                    "direct_activation_mapping_rejected",
                    "direct_activation_capability_noncopyable",
                    "direct_activation_capability_nonserializable",
                    "direct_activation_capability_single_use",
                    "direct_activation_scope_and_decision_digest_bound",
                    "direct_activation_digest_mismatch_fail_closed",
                    "direct_activation_identity_mismatch_fail_closed",
                ],
                "direct_activation_contract_only": {
                    "status": "pass",
                    "native_verified": False,
                },
                "native_direct_activation": native_activation_test,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
