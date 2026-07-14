#!/usr/bin/env python3
"""Thin, injectable Loop facade over workflow-runtime primitives."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence


REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_ORCHESTRATOR = REPO_ROOT / "wuyong-workflow-runtime" / "scripts" / "workflow_orchestrator.py"
WINDOWS_ABSOLUTE_RE = re.compile(r"^[A-Za-z]:[\\/]")
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
RUNTIME_PATH_FIELDS = ("canonical_state_path", "contract_path", "legacy_state_path")
RUNTIME_SUCCESS_STATUSES = {
    "validate-contract": {"ok"},
    "initialize-loop": {"ok", "loop_initialized"},
    "plan-next-iteration": {"ok", "loop_iteration_planned", "loop_max_iterations_reached"},
    "ingest-loop-result": {"ok", "loop_result_ingested"},
    "evaluate-loop-iteration": {"ok", "loop_iteration_evaluated"},
    "loop-status": {"ok", "loop_status"},
    "next-action": {"ok", "next_action_ready"},
}


class RuntimeInvoker(Protocol):
    def invoke(self, command: str, arguments: list[str]) -> dict[str, Any]:
        ...


class BindingStore(Protocol):
    def load(self, loop_id: str) -> dict[str, Any] | None:
        ...

    def save(self, binding: dict[str, Any]) -> None:
        ...


def canonical_payload_hash(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def parse_runtime_result(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        return {
            "status": "FAIL",
            "error_code": "invalid_runtime_response",
            "message": (completed.stderr or completed.stdout or "runtime emitted no JSON").strip(),
            "returncode": completed.returncode,
        }
    if not isinstance(payload, dict):
        return {
            "status": "FAIL",
            "error_code": "invalid_runtime_response",
            "message": "runtime response must be a JSON object",
            "returncode": completed.returncode,
        }
    result = dict(payload)
    result["returncode"] = completed.returncode
    if completed.stderr:
        result.setdefault("runtime_stderr", completed.stderr.strip())
    return result


class SubprocessRuntimeInvoker:
    def invoke(self, command: str, arguments: list[str]) -> dict[str, Any]:
        completed = subprocess.run(
            [sys.executable, str(WORKFLOW_ORCHESTRATOR), command, *arguments, "--format", "json"],
            cwd=REPO_ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        return parse_runtime_result(completed)


class FileBindingStore:
    """One canonical binding record stored at the legacy compatibility path."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self, loop_id: str) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"binding is unreadable: {self.path}") from error
        if not isinstance(payload, dict):
            raise ValueError(f"binding must be a JSON object: {self.path}")
        if str(payload.get("loop_id") or "") != loop_id:
            raise ValueError(f"binding loop_id does not match {loop_id}: {self.path}")
        return payload

    def get(self, loop_id: str) -> dict[str, Any] | None:
        return self.load(loop_id)

    def save(self, binding: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            delete=False,
            dir=self.path.parent,
            prefix=f".{self.path.name}.",
            suffix=".tmp",
        )
        temporary = Path(handle.name)
        try:
            with handle:
                json.dump(binding, handle, ensure_ascii=False, sort_keys=True, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(self.path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def put(self, binding: dict[str, Any]) -> None:
        self.save(binding)


def _runtime_success(command: str, payload: Mapping[str, Any]) -> bool:
    returncode = payload.get("returncode")
    if returncode is not None and returncode != 0:
        return False
    status = str(payload.get("status") or "").strip().lower()
    return status in RUNTIME_SUCCESS_STATUSES.get(command, set())


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


class LoopWorkflowAdapter:
    def __init__(
        self,
        invoker: RuntimeInvoker,
        binding_store: BindingStore,
        *,
        implementation_root: Path | str | None = None,
    ) -> None:
        self.invoker = invoker
        self.binding_store = binding_store
        self.implementation_root = Path(implementation_root or Path.cwd()).resolve()
        self.artifact_root = (self.implementation_root / "codex_artifact").resolve()
        self.runtime_artifact_root = (self.artifact_root / "aiskill-runtime").resolve()
        self.root_boundary_error = ""
        if not _inside(self.artifact_root, self.implementation_root):
            self.root_boundary_error = "codex_artifact resolves outside implementation_root"
        elif not _inside(self.runtime_artifact_root, self.artifact_root):
            self.root_boundary_error = "aiskill-runtime resolves outside codex_artifact"

    def normalize_activation(self, requested_skills: Sequence[str]) -> dict[str, Any]:
        skills = [str(item) for item in requested_skills]
        explicit_loop = "wuyong-loop-task" in skills
        return {
            "canonical_entry": "wuyong-task-wizard",
            "requested_skill": "wuyong-loop-task",
            "activation_source": "explicit-skill",
            "explicit_loop_intent": explicit_loop,
            "route_modifier": "bounded-loop",
            "workflow_pattern": "loop-until-done-skeleton",
            "loop_facade_status": "active" if explicit_loop else "inactive",
            "workflow_runtime_required": explicit_loop,
            "requested_modifiers": ["wuyong-loop-task"] if explicit_loop else [],
            "normalization_status": "canonical" if "wuyong-task-wizard" in skills else "compatibility-normalized",
            "wizard_lifecycle_latched": explicit_loop,
        }

    def _resolve(self, raw: object) -> Path:
        text = str(raw or "").strip()
        if not text:
            raise ValueError("empty path")
        if os.name != "nt" and WINDOWS_ABSOLUTE_RE.match(text):
            raise ValueError("foreign absolute path")
        path = Path(text)
        if not path.is_absolute():
            path = self.implementation_root / path
        return path.resolve(strict=False)

    def _validate_paths(self, payload: Mapping[str, Any]) -> dict[str, Any] | None:
        declared_roots = {
            "implementation_root": self.implementation_root,
            "artifact_root": self.artifact_root,
            "runtime_artifact_root": self.runtime_artifact_root,
        }
        try:
            if self.root_boundary_error:
                raise ValueError(self.root_boundary_error)
            for field, expected in declared_roots.items():
                if not str(payload.get(field) or "").strip():
                    raise ValueError(f"{field} is required")
                if self._resolve(payload[field]) != expected:
                    raise ValueError(f"{field} does not match trusted root")
            for field in RUNTIME_PATH_FIELDS:
                if not str(payload.get(field) or "").strip():
                    raise ValueError(f"{field} is required")
                if not _inside(self._resolve(payload[field]), self.runtime_artifact_root):
                    raise ValueError(f"{field} is outside runtime artifact root")
            if "result_path" in payload and not _inside(self._resolve(payload["result_path"]), self.artifact_root):
                raise ValueError("result_path is outside artifact root")
            store_path = getattr(self.binding_store, "path", None)
            if store_path is not None:
                resolved_store_path = self._resolve(store_path)
                resolved_legacy_path = self._resolve(payload.get("legacy_state_path"))
                if resolved_store_path != resolved_legacy_path:
                    raise ValueError("binding store path does not match legacy_state_path")
                if not _inside(resolved_store_path, self.runtime_artifact_root):
                    raise ValueError("binding store path is outside runtime artifact root")
        except (OSError, RuntimeError, ValueError) as error:
            return {
                "status": "blocked",
                "error_code": "path_violation",
                "message": str(error),
                "runtime_invoked": False,
            }
        return None

    def validate_paths(self, payload: Mapping[str, Any]) -> dict[str, Any] | None:
        """Preflight trusted roots and artifact paths without invoking the runtime."""

        return self._validate_paths(payload)

    def validate_workflow_state(
        self,
        workflow_state: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        """Validate runtime-owned embedded paths before invoking any primitive."""

        try:
            if not isinstance(workflow_state, Mapping):
                raise ValueError("canonical workflow state must be a JSON object")
            canonical_state_path = self._resolve(payload.get("canonical_state_path"))
            expected_workflow_root = canonical_state_path.parent
            expected_contract_path = self._resolve(payload.get("contract_path"))
            if not _inside(expected_workflow_root, self.runtime_artifact_root):
                raise ValueError("canonical workflow root is outside runtime artifact root")
            if not _inside(expected_contract_path, expected_workflow_root):
                raise ValueError("canonical workflow contract is outside workflow root")

            embedded_workflow_id = str(workflow_state.get("workflow_id") or "")
            expected_workflow_id = str(payload.get("workflow_id") or "")
            if not embedded_workflow_id or embedded_workflow_id != expected_workflow_id:
                raise ValueError("workflow_id does not match canonical workflow state")

            embedded_contract_path = self._resolve(workflow_state.get("contract_path"))
            if embedded_contract_path != expected_contract_path:
                raise ValueError("embedded contract_path does not match trusted contract path")
            embedded_workflow_root = self._resolve(workflow_state.get("workflow_root"))
            if embedded_workflow_root != expected_workflow_root:
                raise ValueError("embedded workflow_root does not match canonical state parent")

            embedded_loop_state = str(workflow_state.get("loop_state_path") or "").strip()
            if embedded_loop_state:
                expected_loop_state = (expected_workflow_root / "loop_state.json").resolve(strict=False)
                if self._resolve(embedded_loop_state) != expected_loop_state:
                    raise ValueError("embedded loop_state_path does not match canonical loop state path")
        except (OSError, RuntimeError, ValueError) as error:
            return {
                "status": "blocked",
                "error_code": "path_violation",
                "message": str(error),
                "runtime_invoked": False,
            }
        return None

    def _load_binding(self, loop_id: str) -> dict[str, Any] | None:
        loader = getattr(self.binding_store, "load", None) or getattr(self.binding_store, "get", None)
        if not callable(loader):
            raise TypeError("binding store must provide load() or get()")
        value = loader(loop_id)
        return dict(value) if isinstance(value, dict) else None

    def _save_binding(self, binding: dict[str, Any]) -> None:
        saver = getattr(self.binding_store, "save", None) or getattr(self.binding_store, "put", None)
        if not callable(saver):
            raise TypeError("binding store must provide save() or put()")
        saver(dict(binding))

    @staticmethod
    def _binding_base(payload: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "binding_schema_version": "1",
            "loop_adapter_version": "v1",
            "loop_id": str(payload.get("loop_id") or ""),
            "workflow_id": str(payload.get("workflow_id") or ""),
            "project_slug": str(payload.get("project_slug") or ""),
            "contract_hash": str(payload.get("contract_hash") or ""),
            "contract_path": str(payload.get("contract_path") or ""),
            "canonical_state_path": str(payload.get("canonical_state_path") or ""),
            "legacy_state_path": str(payload.get("legacy_state_path") or ""),
            "implementation_root": str(payload.get("implementation_root") or ""),
            "artifact_root": str(payload.get("artifact_root") or ""),
            "runtime_artifact_root": str(payload.get("runtime_artifact_root") or ""),
        }

    @staticmethod
    def _conflict(message: str) -> dict[str, Any]:
        return {
            "status": "conflict",
            "error_code": "id_conflict",
            "message": message,
            "runtime_invoked": False,
        }

    def _validate_worker_result(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        worker = payload.get("worker_result")
        if not isinstance(worker, Mapping):
            return {"status": "invalid", "error_code": "invalid_result", "ingested": False}
        errors: list[str] = []
        if not str(worker.get("runtime_agent_id") or worker.get("spawn_call_id") or "").strip():
            errors.append("runtime_agent_id|spawn_call_id is required")
        if not str(worker.get("work_unit_id") or "").strip():
            errors.append("work_unit_id is required")
        worker_status = str(worker.get("status") or "").strip().lower()
        if not worker_status:
            errors.append("status is required")
        expected_iteration = str(payload.get("iteration_id") or "").strip()
        worker_iteration = str(worker.get("iteration_id") or "").strip()
        if not worker_iteration or worker_iteration != expected_iteration:
            errors.append("worker iteration_id must match the requested iteration")
        evidence = [str(item) for item in worker.get("evidence_links") or [] if str(item).strip()]
        evidence.extend(str(item) for item in worker.get("source_refs") or [] if str(item).strip())
        for finding in worker.get("findings") or []:
            if not isinstance(finding, Mapping):
                continue
            evidence.extend(str(item) for item in finding.get("evidence_links") or [] if str(item).strip())
            evidence.extend(str(item) for item in finding.get("source_refs") or [] if str(item).strip())
        if worker_status == "done" and not evidence:
            errors.append("status=done requires artifact or source evidence")
        if errors:
            return {
                "status": "invalid",
                "error_code": "invalid_result",
                "errors": errors,
                "ingested": False,
                "verified_completion": False,
                "completion_eligible": False,
            }
        producer = str(worker.get("result_producer_role") or "generator").lower()
        self_graded = bool(worker.get("self_graded_done")) or bool(worker.get("verified_completion"))
        self_graded = self_graded or str(worker.get("completion_decision") or "").lower() == "done"
        self_graded = self_graded or producer in {"evaluator", "independent-evaluator", "verifier", "independent-verifier"}
        if self_graded:
            return {
                "status": "unverified",
                "error_code": "verification_required",
                "ingested": False,
                "verified_completion": False,
                "completion_eligible": False,
            }
        return {
            "status": "validated",
            "ingested": False,
            "verified_completion": False,
            "completion_eligible": False,
            "stop_signal": bool(worker.get("stop_signal")),
            "stop_reason": str(worker.get("stop_reason") or ""),
        }

    @staticmethod
    def _command_sequence(facade_command: str, payload: Mapping[str, Any]) -> list[tuple[str, list[str]]]:
        state = str(payload.get("canonical_state_path") or "")
        iteration = str(payload.get("iteration_id") or "")
        if facade_command == "validate-contract":
            return [("validate-contract", ["--contract", str(payload.get("contract_path") or "")])]
        if facade_command == "init-state":
            return [("initialize-loop", ["--workflow-state", state])]
        if facade_command == "plan-next":
            return [("plan-next-iteration", ["--workflow-state", state])]
        if facade_command == "evaluate-iteration":
            return [
                (
                    "ingest-loop-result",
                    [
                        "--workflow-state",
                        state,
                        "--iteration-id",
                        iteration,
                        "--result",
                        str(payload.get("result_path") or ""),
                    ],
                ),
                ("evaluate-loop-iteration", ["--workflow-state", state, "--iteration-id", iteration]),
            ]
        if facade_command == "status":
            return [
                ("loop-status", ["--workflow-state", state]),
                ("next-action", ["--workflow-state", state]),
            ]
        raise ValueError(f"unsupported facade command: {facade_command}")

    def execute(
        self,
        *,
        facade_command: str,
        operation_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        if facade_command in {"validate-worker-result", "evaluate-iteration"} and not str(
            payload.get("result_path") or ""
        ).strip():
            return {
                "status": "blocked",
                "error_code": "path_violation",
                "message": "result_path is required",
                "runtime_invoked": False,
            }
        path_error = self._validate_paths(payload)
        if path_error:
            return path_error
        missing_identity = [
            field
            for field in ("loop_id", "workflow_id", "contract_hash")
            if not str(payload.get(field) or "").strip()
        ]
        if not operation_id:
            missing_identity.append("operation_id")
        if missing_identity:
            return self._conflict(f"required identity fields are missing: {', '.join(missing_identity)}")
        if not SHA256_RE.fullmatch(str(payload.get("contract_hash") or "")):
            return self._conflict("contract_hash must be canonical sha256")
        if facade_command == "validate-worker-result":
            return self._validate_worker_result(payload)

        payload_hash = canonical_payload_hash(payload)
        loop_id = str(payload.get("loop_id") or "")
        try:
            binding = self._load_binding(loop_id)
        except (OSError, TypeError, ValueError) as error:
            return self._conflict(str(error))
        expected = self._binding_base(payload)
        pending_resume = False
        if binding:
            for field in (
                "loop_id",
                "workflow_id",
                "project_slug",
                "contract_hash",
                "contract_path",
                "canonical_state_path",
                "legacy_state_path",
                "implementation_root",
                "artifact_root",
                "runtime_artifact_root",
            ):
                if str(binding.get(field) or "") != str(expected.get(field) or ""):
                    return self._conflict(f"binding field changed: {field}")
            operation_ledger = binding.get("operation_ledger")
            if operation_ledger is not None and not isinstance(operation_ledger, dict):
                return self._conflict("operation_ledger must be an object")
            ledger_entry = operation_ledger.get(operation_id) if isinstance(operation_ledger, dict) else None
            if ledger_entry is not None:
                if not isinstance(ledger_entry, dict):
                    return self._conflict("operation ledger entry must be an object")
                if str(ledger_entry.get("payload_hash") or "") != payload_hash:
                    return self._conflict("operation_id replayed with a different payload")
                if str(ledger_entry.get("facade_command") or "") != facade_command:
                    return self._conflict("operation_id replayed for a different facade command")
                replayed_results = ledger_entry.get("runtime_results")
                return {
                    "status": "already_applied",
                    "binding": binding,
                    "runtime_results": replayed_results if isinstance(replayed_results, list) else [],
                    "runtime_invoked": False,
                }
            if str(binding.get("last_operation_id") or "") == operation_id:
                if str(binding.get("last_payload_hash") or "") != payload_hash:
                    return self._conflict("operation_id replayed with a different payload")
                last_facade_command = str(binding.get("last_facade_command") or "")
                if last_facade_command and last_facade_command != facade_command:
                    return self._conflict("operation_id replayed for a different facade command")
                if str(binding.get("last_payload_hash") or "") == payload_hash:
                    replayed_results = binding.get("last_runtime_results")
                    return {
                        "status": "already_applied",
                        "binding": binding,
                        "runtime_results": replayed_results if isinstance(replayed_results, list) else [],
                        "runtime_invoked": False,
                    }
            pending_operation = str(binding.get("pending_operation_id") or "")
            if pending_operation:
                if pending_operation != operation_id or str(binding.get("pending_payload_hash") or "") != payload_hash:
                    return self._conflict("pending operation conflicts with requested payload")
                pending_facade_command = str(binding.get("pending_facade_command") or "")
                if pending_facade_command and pending_facade_command != facade_command:
                    return self._conflict("pending operation belongs to a different facade command")
                if facade_command != "evaluate-iteration" or binding.get("pending_phase") != "ingest_applied":
                    return self._conflict("unsupported pending operation phase")
                pending_resume = True

        try:
            sequence = self._command_sequence(facade_command, payload)
        except ValueError as error:
            return {"status": "blocked", "error_code": "invalid_command", "message": str(error), "runtime_invoked": False}
        if pending_resume:
            sequence = sequence[1:]

        results: list[dict[str, Any]] = []
        for command, arguments in sequence:
            result = self.invoker.invoke(command, arguments)
            results.append(result)
            if not _runtime_success(command, result):
                return {
                    "status": "runtime_failed",
                    "error_code": str(result.get("error_code") or "runtime_error"),
                    "runtime_results": results,
                    "runtime_invoked": True,
                }
            if facade_command == "evaluate-iteration" and command == "ingest-loop-result":
                pending = {**(binding or expected), **expected}
                pending.pop("last_operation_id", None)
                pending.pop("last_payload_hash", None)
                pending.update(
                    {
                        "pending_operation_id": operation_id,
                        "pending_payload_hash": payload_hash,
                        "pending_facade_command": facade_command,
                        "pending_phase": "ingest_applied",
                    }
                )
                self._save_binding(pending)
                binding = pending

        if facade_command in {"validate-contract", "status"}:
            return {
                "status": "ok",
                "binding": binding or expected,
                "runtime_results": results,
                "runtime_invoked": bool(results),
            }

        completed = {**(binding or expected), **expected}
        for field in ("pending_operation_id", "pending_payload_hash", "pending_facade_command", "pending_phase"):
            completed.pop(field, None)
        completed["last_operation_id"] = operation_id
        completed["last_payload_hash"] = payload_hash
        completed["last_facade_command"] = facade_command
        completed["last_runtime_results"] = results
        operation_ledger = completed.get("operation_ledger")
        ledger = dict(operation_ledger) if isinstance(operation_ledger, dict) else {}
        ledger[operation_id] = {
            "facade_command": facade_command,
            "payload_hash": payload_hash,
            "runtime_results": results,
        }
        completed["operation_ledger"] = ledger
        self._save_binding(completed)
        return {
            "status": "ok",
            "binding": completed,
            "runtime_results": results,
            "runtime_invoked": bool(results),
        }
