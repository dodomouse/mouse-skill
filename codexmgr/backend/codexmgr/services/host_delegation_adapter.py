"""真实 Host 使用的同进程 delegation embedding adapter。

公开 CLI 不能构造或传输 opaque capability。真实 Host 必须在持有实际
runtime identity 与执行结果的同一进程内，调用本 adapter 记录 assignment
和 result；adapter 是生产调用链中唯一持有 HostDelegationAuthority 的对象。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from codexmgr.services import runtime_db
import importlib

from codexmgr.services.host_delegation_capability import (
    HostDelegationAuthority,
    HostDelegationCapabilityError,
)


class HostDelegationUnavailableError(RuntimeError):
    """当前宿主没有提供可验证的 native delegation capability。"""


class HostDelegationAdapter:
    """把真实 Host observation 绑定为 CodexMgr 可验证的 delegation evidence。"""

    __slots__ = ("__authority", "__host_binding", "_database_path", "_task_context_root")

    def __init__(
        self,
    ) -> None:
        raise HostDelegationUnavailableError(
            "HostDelegationAdapter requires a verified native Host binding"
        )

    @classmethod
    def from_current_host(
        cls,
        *,
        task_context_root: str | None = None,
        database_path: str | None = None,
    ) -> "HostDelegationAdapter":
        """从真实 native Host 获取 binding；缺失时明确 blocked。"""

        if task_context_root is not None and database_path is not None:
            raise ValueError("provide task_context_root or database_path, not both")
        try:
            provider = importlib.import_module("_codex_host_delegation")
            current_binding = getattr(provider, "current_binding")
            host_binding = current_binding()
            authority = HostDelegationAuthority._from_native_host_binding(host_binding)
        except (ImportError, AttributeError, HostDelegationCapabilityError) as exc:
            raise HostDelegationUnavailableError(
                "native Host delegation capability is unavailable; "
                "real_parallel evidence remains blocked"
            ) from exc
        self = object.__new__(cls)
        self._task_context_root = task_context_root
        self._database_path = database_path
        self.__host_binding = host_binding
        self.__authority = authority
        return self

    @classmethod
    def availability(cls) -> dict[str, str | bool]:
        try:
            cls.from_current_host()
        except HostDelegationUnavailableError as exc:
            return {"available": False, "status": "blocked", "reason": str(exc)}
        return {"available": True, "status": "available", "reason": ""}

    def record_assignment(
        self,
        *,
        habit_run_id: str,
        role: str,
        assignment_id: str,
        work_unit_id: str,
        owned_paths: list[str],
        dependencies: list[str],
        runtime_agent_id: str | None = None,
        spawn_call_id: str | None = None,
        started_at: str | None = None,
        process_id: str | None = None,
        acceptance: list[Any] | None = None,
        integration_owner: str | None = None,
        scope: str | None = None,
        scope_key: str | None = None,
        parallel_group: str | None = None,
        resource_class: str | None = None,
        candidate_id: str | None = None,
        worktree_id: str | None = None,
        dedupe_key: str | None = None,
        one_line_result: str | None = None,
        evidence: dict[str, Any] | None = None,
        host_assignment_attestation: object,
    ) -> dict[str, Any]:
        """记录已由真实 Host 启动的 assignment，并写入权威 assignment evidence。"""

        observed_started_at = started_at or datetime.now(timezone.utc).isoformat()
        payload = {
            "habit_run_id": habit_run_id,
            "assignment_id": assignment_id,
            "work_unit_id": work_unit_id,
            "runtime_agent_id": runtime_agent_id,
            "spawn_call_id": spawn_call_id,
            "owned_paths": list(owned_paths),
            "dependencies": list(dependencies),
            "started_at": observed_started_at,
        }
        capability = self.__authority.issue_assignment(
            **payload,
            host_assignment_attestation=host_assignment_attestation,
        )
        return runtime_db.add_habit_agent(
            **self._database_target(),
            habit_run_id=habit_run_id,
            role=role,
            process_id=process_id,
            runtime_agent_id=runtime_agent_id,
            spawn_call_id=spawn_call_id,
            assignment_id=assignment_id,
            work_unit_id=work_unit_id,
            owned_paths=owned_paths,
            dependencies=dependencies,
            acceptance=acceptance,
            integration_owner=integration_owner,
            scope=scope,
            scope_key=scope_key,
            parallel_group=parallel_group,
            resource_class=resource_class,
            candidate_id=candidate_id,
            worktree_id=worktree_id,
            dedupe_key=dedupe_key,
            status="running",
            one_line_result=one_line_result,
            evidence=evidence,
            assignment_capability=capability,
        )

    def record_result(
        self,
        *,
        habit_agent_id: str,
        result_reference: str,
        evidence_digest: str,
        runtime_agent_id: str | None = None,
        spawn_call_id: str | None = None,
        one_line_result: str | None = None,
        evidence: dict[str, Any] | None = None,
        host_result_attestation: object,
    ) -> dict[str, Any]:
        """记录真实 Host 收到的 terminal result，并写入权威 result evidence。"""

        payload = {
            "habit_agent_id": habit_agent_id,
            "runtime_agent_id": runtime_agent_id,
            "spawn_call_id": spawn_call_id,
            "result_reference": result_reference,
            "evidence_digest": evidence_digest,
            "status": "completed",
        }
        capability = self.__authority.issue_result(
            **payload,
            host_result_attestation=host_result_attestation,
        )
        return runtime_db.complete_habit_agent(
            **self._database_target(),
            habit_agent_id=habit_agent_id,
            result_reference=result_reference,
            one_line_result=one_line_result,
            evidence=evidence,
            result_capability=capability,
        )

    def _database_target(self) -> dict[str, str | None]:
        return {
            "task_context_root": self._task_context_root,
            "database_path": self._database_path,
        }


__all__ = ["HostDelegationAdapter", "HostDelegationUnavailableError"]
