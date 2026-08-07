"""Single-process production entry for trusted verification execution."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Mapping

import trusted_command_runner

VERIFICATION_GATE_PATH = Path(__file__).resolve().with_name(
    "verification_gate_runtime.py"
)
VERIFICATION_MODULE_SCRIPTS = (
    Path(__file__).resolve().parents[4]
    / "internal-modules"
    / "wuyong-verification-gate"
    / "scripts"
)
ROUTE_ENGINE_PATH = (
    Path(__file__).resolve().parents[5]
    / "scripts"
    / "wuyong_route_engine.py"
)
MAX_TIMEOUT_SECONDS = 3600.0
DIRTY_PATCH_WAIVER_DECISION = "accept_current_content_as_authoritative"
DIRTY_PATCH_WAIVER_FIELDS = (
    "file",
    "acceptance_id",
    "authorization_reference",
    "decision",
    "baseline_fingerprint",
    "current_fingerprint",
    "task_diff_sha256",
    "authorized_at",
)


class VerificationRuntimeError(ValueError):
    """The execution contract is invalid or cannot be executed."""


_SHELLS = {
    "bash",
    "cmd",
    "command",
    "cscript",
    "dash",
    "fish",
    "ksh",
    "powershell",
    "pwsh",
    "sh",
    "wscript",
    "zsh",
}
_DESTRUCTIVE_TOOLS = {
    "apt",
    "apt-get",
    "brew",
    "choco",
    "cipher",
    "dd",
    "del",
    "diskpart",
    "erase",
    "format",
    "launchctl",
    "mkfs",
    "move-item",
    "reg",
    "regedit",
    "remove-item",
    "ren",
    "rename-item",
    "rm",
    "rmdir",
    "sc",
    "service",
    "shutdown",
    "systemctl",
    "winget",
}
_EXTERNAL_BOUNDARY_TOOLS = {
    "ansible",
    "ansible-playbook",
    "aws",
    "az",
    "curl",
    "docker",
    "gcloud",
    "gh",
    "helm",
    "Invoke-RestMethod".lower(),
    "Invoke-WebRequest".lower(),
    "kubectl",
    "podman",
    "scp",
    "ssh",
    "terraform",
    "wget",
}
_READ_ONLY_GIT = {
    "check-ignore",
    "diff",
    "ls-files",
    "rev-parse",
    "status",
}
_PYTHON_MODULES = {
    "compileall",
    "mypy",
    "nox",
    "py_compile",
    "pyright",
    "pytest",
    "ruff",
    "tox",
    "unittest",
}
_SAFE_COMMANDS = {
    "cargo",
    "cmake",
    "ctest",
    "dotnet",
    "eslint",
    "go",
    "gradle",
    "gradlew",
    "make",
    "mvn",
    "mvnw",
    "npm",
    "pnpm",
    "tsc",
    "yarn",
}
_DANGEROUS_WORDS = {
    "apply",
    "auth",
    "credential",
    "delete",
    "deploy",
    "destroy",
    "install",
    "login",
    "logout",
    "migrate",
    "password",
    "production",
    "publish",
    "rollback",
    "secret",
    "token",
    "uninstall",
    "upgrade",
}


def _command_name(value: str) -> str:
    name = Path(value).name.casefold()
    for suffix in (".exe", ".cmd", ".bat", ".com"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _script_is_verifier(path: Path) -> bool:
    lowered = "/".join(part.casefold() for part in path.parts)
    stem = path.stem.casefold()
    return (
        any(part in lowered.split("/") for part in ("test", "tests", "selftests"))
        or stem.startswith(("test_", "validate_", "check_", "verify_"))
        or stem.endswith(("_test", "_selftest"))
        or "verification" in stem
        or stem.startswith("run_") and "test" in stem
        or stem in {
            "build_skill_capability_registry",
            "docs_list",
            "run_all_checks",
            "run_all_checks_protected",
            "wuyong_skill_versions",
        }
    )


def _reject_dangerous_words(argv: list[str]) -> None:
    for value in argv[1:]:
        normalized = value.casefold().lstrip("-/")
        candidate = normalized.split("=", 1)[0]
        if candidate in _DANGEROUS_WORDS or normalized in _DANGEROUS_WORDS:
            raise VerificationRuntimeError(
                "verification command crosses a production, credential, "
                "package-mutation, or publish boundary"
            )


def _validate_path_arguments(argv: list[str], cwd: Path, root: Path) -> None:
    for raw in argv[1:]:
        candidate = raw.split("=", 1)[1] if raw.startswith("-") and "=" in raw else raw
        if "://" in candidate:
            raise VerificationRuntimeError(
                "verification policy blocks URL/network arguments"
            )
        if candidate.startswith("@"):
            raise VerificationRuntimeError(
                "verification policy blocks indirect response/config files"
            )
        selector_path = candidate.split("::", 1)[0]
        path = Path(selector_path)
        if ".." in path.parts:
            raise VerificationRuntimeError(
                "verification command path may not traverse outside repository_root"
            )
        if path.is_absolute() and not _inside(path.resolve(strict=False), root):
            raise VerificationRuntimeError(
                "verification command path must be inside repository_root"
            )
        if (
            not path.is_absolute()
            and (
                "/" in selector_path
                or "\\" in selector_path
                or selector_path.startswith(".")
                or (cwd / path).exists()
            )
        ):
            resolved = (cwd / path).resolve(strict=False)
            if not _inside(resolved, root):
                raise VerificationRuntimeError(
                    "verification command relative path must resolve inside repository_root"
                )


def _validate_python(
    argv: list[str],
    cwd: Path,
    repository_root: Path,
) -> None:
    if any(
        item in {"--command", "-e", "--eval"}
        or item == "-c"
        or item.startswith("-c")
        for item in argv[1:]
    ):
        raise VerificationRuntimeError(
            "verification policy blocks interpreter inline evaluation"
        )
    position = 1
    while position < len(argv) and argv[position] in {
        "-B",
        "-E",
        "-I",
        "-O",
        "-OO",
        "-P",
        "-S",
        "-s",
        "-u",
        "-v",
        "-V",
        "-x",
        "-3",
    }:
        position += 1
    if position >= len(argv):
        raise VerificationRuntimeError("python verification target is required")
    if argv[position] == "-m":
        if position + 1 >= len(argv):
            raise VerificationRuntimeError("python -m module is required")
        module = argv[position + 1].casefold()
        if module not in _PYTHON_MODULES:
            raise VerificationRuntimeError(
                f"python module is not an allowed verification tool: {module}"
            )
        return
    script = Path(argv[position])
    resolved_script = (
        script.resolve(strict=False)
        if script.is_absolute()
        else (cwd / script).resolve(strict=False)
    )
    if (
        resolved_script.suffix.casefold() != ".py"
        or not _inside(resolved_script, repository_root)
        or not _script_is_verifier(resolved_script.relative_to(repository_root))
    ):
        raise VerificationRuntimeError(
            "python verification script must be a verifier inside repository_root"
        )


def _first_action(argv: list[str]) -> tuple[str, int]:
    for index, item in enumerate(argv[1:], start=1):
        if not item.startswith("-"):
            return item.casefold(), index
    return "", len(argv)


def _validate_tool_action(executable: str, argv: list[str]) -> None:
    action, position = _first_action(argv)
    if executable in {"cargo", "go", "dotnet"}:
        allowed = {
            "cargo": {"build", "check", "clippy", "fmt", "nextest", "test"},
            "go": {"build", "test", "vet"},
            "dotnet": {"build", "format", "test"},
        }[executable]
        if action not in allowed:
            raise VerificationRuntimeError(
                f"{executable} action is not repository verification: {action}"
            )
        return
    if executable in {"npm", "pnpm", "yarn"}:
        if action == "run":
            script = (
                argv[position + 1].casefold()
                if position + 1 < len(argv)
                else ""
            )
            boundary = script.replace("_", "-").split(":", 1)[0]
            if not script or boundary in _DANGEROUS_WORDS or boundary in {
                "serve",
                "start",
            }:
                raise VerificationRuntimeError(
                    "package-manager run target is not repository verification"
                )
        elif action not in {"build", "check", "lint", "test"}:
            raise VerificationRuntimeError(
                f"{executable} action is not repository verification: {action}"
            )
        return
    if executable in {"gradle", "gradlew", "make", "mvn", "mvnw"}:
        if action not in {
            "all",
            "build",
            "check",
            "full",
            "lint",
            "quick",
            "test",
            "validate",
            "verify",
        }:
            raise VerificationRuntimeError(
                f"{executable} target is not repository verification: {action}"
            )
        return
    if executable == "cmake":
        if "-P" in argv[1:] or "-E" in argv[1:]:
            raise VerificationRuntimeError(
                "cmake script/meta-command mode is not allowed"
            )
        if "--build" not in argv[1:] and not (
            "-S" in argv[1:] and "-B" in argv[1:]
        ):
            raise VerificationRuntimeError(
                "cmake permits only explicit configure or build profiles"
            )


def _resolve_trusted_executable(
    argv: list[str],
    executable: str,
    repository_root: Path,
    cwd: Path,
) -> list[str]:
    raw = Path(argv[0])
    explicit_path = (
        raw.is_absolute()
        or "/" in argv[0]
        or "\\" in argv[0]
    )
    if executable in {"python", "python3"} or executable.startswith("python3."):
        trusted_python = Path(sys.executable).resolve(strict=True)
        if explicit_path:
            candidate = (
                raw.resolve(strict=True)
                if raw.is_absolute()
                else (cwd / raw).resolve(strict=True)
            )
            if candidate != trusted_python:
                raise VerificationRuntimeError(
                    "python executable must match the trusted host interpreter"
                )
        return [str(trusted_python), *argv[1:]]
    if executable == "py":
        if explicit_path:
            raise VerificationRuntimeError(
                "explicit py launcher paths are not accepted"
            )
    elif explicit_path:
        if executable in {"gradlew", "mvnw"}:
            candidate = (cwd / raw).resolve(strict=True)
            if _inside(candidate, repository_root):
                return [str(candidate), *argv[1:]]
        raise VerificationRuntimeError(
            "explicit executable paths are not accepted by verification policy"
        )
    resolved = shutil.which(argv[0])
    if not resolved:
        raise VerificationRuntimeError(
            f"verification executable is unavailable: {argv[0]}"
        )
    candidate = Path(resolved).resolve(strict=True)
    if _inside(candidate, repository_root):
        raise VerificationRuntimeError(
            "verification executable may not be resolved from repository_root"
        )
    return [str(candidate), *argv[1:]]


def _validate_verification_argv(
    argv: list[str],
    cwd: Path,
    repository_root: Path,
) -> list[str]:
    """Apply a deterministic, non-authorizing repository verification policy."""

    executable = _command_name(argv[0])
    if executable in _SHELLS:
        raise VerificationRuntimeError("verification policy blocks shell execution")
    if executable in _DESTRUCTIVE_TOOLS:
        raise VerificationRuntimeError(
            "verification policy blocks destructive filesystem/system commands"
        )
    if executable in _EXTERNAL_BOUNDARY_TOOLS:
        raise VerificationRuntimeError(
            "verification policy blocks production, credential, network, "
            "container, and publish tools"
        )
    _validate_path_arguments(argv, cwd, repository_root)
    _reject_dangerous_words(argv)
    if executable == "git":
        if any(
            item in {"--ext-diff", "--textconv"}
            for item in argv[1:]
        ):
            raise VerificationRuntimeError(
                "verification policy blocks Git external helpers"
            )
        subcommand = ""
        subcommand_index = 0
        for index, item in enumerate(argv[1:], start=1):
            if not item.startswith("-"):
                subcommand = item.casefold()
                subcommand_index = index
                break
        if subcommand not in _READ_ONLY_GIT:
            raise VerificationRuntimeError(
                "verification policy permits only read-only Git commands"
            )
        if subcommand == "diff":
            argv = [
                *argv[: subcommand_index + 1],
                "--no-ext-diff",
                "--no-textconv",
                *argv[subcommand_index + 1 :],
            ]
        return _resolve_trusted_executable(argv, executable, repository_root, cwd)
    if executable in {"python", "python3", "py"} or executable.startswith("python3."):
        _validate_python(argv, cwd, repository_root)
        return _resolve_trusted_executable(argv, executable, repository_root, cwd)
    if executable in {"node", "perl", "php", "ruby"}:
        raise VerificationRuntimeError(
            "verification policy blocks general-purpose interpreter execution"
        )
    if executable not in _SAFE_COMMANDS:
        raise VerificationRuntimeError(
            f"command is not an allowed repository verification tool: {executable}"
        )
    _validate_tool_action(executable, argv)
    return _resolve_trusted_executable(argv, executable, repository_root, cwd)


def _unknown_fields(
    value: Mapping[str, Any],
    allowed: set[str],
    field: str,
) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise VerificationRuntimeError(
            f"{field} contains unknown fields: {', '.join(unknown)}"
        )


def _load_gate() -> Any:
    sys.modules.setdefault("wuyong_trusted_command_runner", trusted_command_runner)
    name = "wuyong_verification_gate"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, VERIFICATION_GATE_PATH)
    if spec is None or spec.loader is None:
        raise VerificationRuntimeError(
            f"cannot load Verification Gate: {VERIFICATION_GATE_PATH}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_review_modules() -> tuple[Any, Any]:
    scripts = str(VERIFICATION_MODULE_SCRIPTS)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import independent_review_provenance
    import review_bundle

    return independent_review_provenance, review_bundle


def _load_route_engine() -> Any:
    name = "wuyong_route_engine"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, ROUTE_ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise VerificationRuntimeError(
            f"cannot load Host route engine: {ROUTE_ENGINE_PATH}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_contract(path: Path) -> dict[str, Any]:
    def reject_nonstandard_number(value: str) -> None:
        raise ValueError(f"non-standard JSON number is forbidden: {value}")

    try:
        payload = json.loads(
            path.read_text(encoding="utf-8-sig"),
            parse_constant=reject_nonstandard_number,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise VerificationRuntimeError(f"invalid verification contract: {exc}") from exc
    if not isinstance(payload, dict):
        raise VerificationRuntimeError("verification contract must be a JSON object")
    return payload


def _execution_specs(contract: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw_specs = contract.get("commands")
    if not isinstance(raw_specs, list) or not raw_specs:
        raise VerificationRuntimeError("commands must be a non-empty array")
    specs: list[dict[str, Any]] = []
    command_ids: set[str] = set()
    evidence_ids: set[str] = set()
    for index, raw in enumerate(raw_specs, start=1):
        if not isinstance(raw, Mapping):
            raise VerificationRuntimeError(f"commands[{index}] must be an object")
        _unknown_fields(
            raw,
            {"id", "argv", "evidence_id", "oracle", "timeout_seconds"},
            f"commands[{index}]",
        )
        raw_command_id = raw.get("id")
        raw_evidence_id = raw.get("evidence_id")
        command_id = (
            raw_command_id.strip() if isinstance(raw_command_id, str) else ""
        )
        evidence_id = (
            raw_evidence_id.strip() if isinstance(raw_evidence_id, str) else ""
        )
        argv = raw.get("argv")
        oracle = raw.get("oracle")
        timeout_seconds = raw.get("timeout_seconds", 300)
        if not command_id or command_id in command_ids:
            raise VerificationRuntimeError(
                f"commands[{index}].id must be present and unique"
            )
        if not evidence_id or evidence_id in evidence_ids:
            raise VerificationRuntimeError(
                f"commands[{index}].evidence_id must be present and unique"
            )
        if (
            isinstance(argv, (str, bytes))
            or not isinstance(argv, list)
            or not argv
            or not all(isinstance(item, str) and item for item in argv)
        ):
            raise VerificationRuntimeError(
                f"commands[{index}].argv must be a non-empty string array"
            )
        if not isinstance(oracle, Mapping):
            raise VerificationRuntimeError(
                f"commands[{index}].oracle must be an object"
            )
        oracle_type = str(oracle.get("type") or "").strip()
        if oracle_type == "output_contains":
            _unknown_fields(
                oracle,
                {"type", "all", "none", "ignore_case"},
                f"commands[{index}].oracle",
            )
            required = oracle.get("all")
            required_items = [required] if isinstance(required, str) else required
            forbidden = oracle.get("none", [])
            forbidden_items = [forbidden] if isinstance(forbidden, str) else forbidden
            if (
                not isinstance(required_items, list)
                or not required_items
                or not all(isinstance(item, str) and item for item in required_items)
                or not isinstance(forbidden_items, list)
                or not all(isinstance(item, str) and item for item in forbidden_items)
                or (
                    "ignore_case" in oracle
                    and type(oracle.get("ignore_case")) is not bool
                )
            ):
                raise VerificationRuntimeError(
                    f"commands[{index}].oracle output_contains is invalid"
                )
        elif oracle_type == "json_equals":
            _unknown_fields(
                oracle,
                {"type", "field", "expected"},
                f"commands[{index}].oracle",
            )
            field = oracle.get("field")
            if (
                not isinstance(field, str)
                or not field.strip()
                or "expected" not in oracle
            ):
                raise VerificationRuntimeError(
                    f"commands[{index}].oracle json_equals is invalid"
                )
        else:
            raise VerificationRuntimeError(
                f"commands[{index}].oracle.type is unsupported"
            )
        if isinstance(timeout_seconds, bool) or not isinstance(
            timeout_seconds, (int, float)
        ) or not math.isfinite(timeout_seconds) or not (
            0 < timeout_seconds <= MAX_TIMEOUT_SECONDS
        ):
            raise VerificationRuntimeError(
                f"commands[{index}].timeout_seconds must be finite, positive, "
                f"and <= {MAX_TIMEOUT_SECONDS:g}"
            )
        command_ids.add(command_id)
        evidence_ids.add(evidence_id)
        specs.append(
            {
                "id": command_id,
                "evidence_id": evidence_id,
                "argv": list(argv),
                "oracle": dict(oracle),
                "timeout_seconds": float(timeout_seconds),
            }
        )
    return specs


def _gate_payload(contract: Mapping[str, Any]) -> dict[str, Any]:
    _unknown_fields(
        contract,
        {
            "acceptance_criteria",
            "commands",
            "command_results",
            "evidence",
            "claimed_changed_files",
            "changed_files",
            "allowed_paths",
            "primary_goal",
            "scope_session_id",
            "scope_contract_sha256",
            "expected_write_paths",
            "expected_write_roots",
            "no_touch",
            "authorized_dirty_files",
            "authorized_dirty_file_reason",
            "authorized_scope_expansions",
            "change_scope_map",
            "change_budget",
            "independent_review_required",
            "independent_review_requirement",
        },
        "contract",
    )
    criteria = contract.get("acceptance_criteria")
    if not isinstance(criteria, list) or not criteria:
        raise VerificationRuntimeError(
            "acceptance_criteria must be a non-empty array"
        )
    for index, criterion in enumerate(criteria, start=1):
        if not isinstance(criterion, Mapping):
            raise VerificationRuntimeError(
                f"acceptance_criteria[{index}] must be an object"
            )
        _unknown_fields(
            criterion,
            {"id", "criterion", "status", "command_ids", "evidence_ids"},
            f"acceptance_criteria[{index}]",
        )
        if not all(
            key in criterion
            for key in ("id", "criterion", "status", "command_ids", "evidence_ids")
        ):
            raise VerificationRuntimeError(
                f"acceptance_criteria[{index}] is missing required fields"
            )
        if (
            not isinstance(criterion.get("id"), str)
            or not criterion["id"].strip()
            or not isinstance(criterion.get("criterion"), str)
            or not criterion["criterion"].strip()
            or criterion.get("status") != "pass"
        ):
            raise VerificationRuntimeError(
                f"acceptance_criteria[{index}] has invalid id, criterion, or status"
            )
        for field in ("command_ids", "evidence_ids"):
            value = criterion.get(field)
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(item, str) and item.strip() for item in value)
                or len(value) != len(set(value))
            ):
                raise VerificationRuntimeError(
                    f"acceptance_criteria[{index}].{field} must be a unique non-empty string array"
                )
    for field in (
        "claimed_changed_files",
        "changed_files",
        "allowed_paths",
        "expected_write_paths",
        "no_touch",
        "authorized_dirty_files",
        "authorized_scope_expansions",
    ):
        value = contract.get(field, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise VerificationRuntimeError(f"{field} must be a string array")
    if contract.get("authorized_scope_expansions"):
        raise VerificationRuntimeError(
            "authorized_scope_expansions cannot be preloaded; "
            "it is derived from the Scope Session authorization receipts"
        )
    change_scope_map = contract.get("change_scope_map", [])
    if not isinstance(change_scope_map, list) or not all(
        isinstance(item, Mapping) for item in change_scope_map
    ):
        raise VerificationRuntimeError("change_scope_map must be an object array")
    change_budget = contract.get("change_budget")
    if change_budget is not None and not isinstance(change_budget, Mapping):
        raise VerificationRuntimeError("change_budget must be an object")
    independent_review_required = contract.get("independent_review_required", False)
    if type(independent_review_required) is not bool:
        raise VerificationRuntimeError("independent_review_required must be boolean")
    serialized_review_requirement = contract.get("independent_review_requirement")
    if serialized_review_requirement is not None and not isinstance(
        serialized_review_requirement, Mapping
    ):
        raise VerificationRuntimeError(
            "independent_review_requirement must be an object"
        )
    if isinstance(serialized_review_requirement, Mapping):
        requirement_fields = {
            "required",
            "primary_route_id",
            "policy_schema_version",
            "policy_sha256",
            "matched_trigger_ids",
            "policy_load_status",
            "policy_load_fail_closed_reason",
            "normalization_sources",
            "instruction_sha256",
        }
        if set(serialized_review_requirement) != requirement_fields:
            raise VerificationRuntimeError(
                "independent_review_requirement has an invalid shape"
            )
        if type(serialized_review_requirement.get("required")) is not bool:
            raise VerificationRuntimeError(
                "independent_review_requirement.required must be boolean"
            )
    caller_results = contract.get("command_results")
    caller_evidence = contract.get("evidence")
    if "command_results" in contract and caller_results != []:
        raise VerificationRuntimeError(
            "run-and-evaluate rejects caller-supplied command_results"
        )
    if "evidence" in contract and caller_evidence != []:
        raise VerificationRuntimeError(
            "run-and-evaluate rejects caller-supplied evidence"
        )
    claimed = contract.get("claimed_changed_files")
    if claimed is None:
        claimed = contract.get("changed_files") or []
    payload = {
        "acceptance_criteria": deepcopy(criteria),
        "command_results": [],
        "evidence": [],
        "claimed_changed_files": deepcopy(claimed),
        "allowed_paths": deepcopy(contract.get("allowed_paths") or []),
        "primary_goal": str(contract.get("primary_goal") or "").strip(),
        "scope_session_id": str(contract.get("scope_session_id") or "").strip(),
        "scope_contract_sha256": str(
            contract.get("scope_contract_sha256") or ""
        ).strip(),
        "expected_write_paths": deepcopy(contract.get("expected_write_paths") or []),
        "expected_write_roots": deepcopy(contract.get("expected_write_roots") or []),
        "no_touch": deepcopy(contract.get("no_touch") or []),
        "authorized_dirty_files": deepcopy(
            contract.get("authorized_dirty_files") or []
        ),
        "authorized_dirty_file_reason": deepcopy(
            contract.get("authorized_dirty_file_reason") or {}
        ),
        "authorized_scope_expansions": deepcopy(
            contract.get("authorized_scope_expansions") or []
        ),
        "change_scope_map": deepcopy(change_scope_map),
        "independent_review_required": independent_review_required,
        "serialized_independent_review_requirement": deepcopy(
            serialized_review_requirement
        ),
    }
    if change_budget is not None:
        payload["change_budget"] = deepcopy(change_budget)
    return payload

def _mark_temporary_evidence_cleaned(result: dict[str, Any]) -> None:
    for field in ("accepted_evidence", "rejected_evidence"):
        rows = result.get(field)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict) and "reference" in row:
                row["reference"] = "<temporary-evidence-cleaned>"
                row["retained"] = False
    result["evidence_lifecycle"] = "temporary-cleaned"


def _scope_blocked_result(
    reason: str,
    audit: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "status": "BLOCKED",
        "completion_decision": "blocked",
        "verification_status": "blocked",
        "reason": reason,
        "scope_audit": dict(audit or {}),
        "command_results": [],
        "accepted_evidence": [],
    }


def _scope_unverified_result(
    reason: str,
    audit: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "status": "UNVERIFIED",
        "completion_decision": "unverified",
        "verification_status": "unverified",
        "reason": reason,
        "scope_audit": dict(audit or {}),
        "command_results": [],
        "accepted_evidence": [],
    }


def _task_diff_sha256(audit: Mapping[str, Any] | None) -> str:
    if not isinstance(audit, Mapping):
        return ""
    actual_diff = audit.get("actual_diff")
    if not isinstance(actual_diff, Mapping):
        return ""
    value = actual_diff.get("task_diff_sha256")
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        return ""
    return value


def _verification_command_modified_scope(
    pre_audit: Mapping[str, Any] | None,
    post_audit: Mapping[str, Any],
) -> bool:
    pre_files = list((pre_audit or {}).get("actual_changed_files") or [])
    post_files = list(post_audit.get("actual_changed_files") or [])
    pre_task_diff_sha256 = _task_diff_sha256(pre_audit)
    post_task_diff_sha256 = _task_diff_sha256(post_audit)
    write_diff_present = bool(pre_files or post_files)
    return bool(
        post_audit.get("status") != "in_scope"
        or pre_files != post_files
        or (
            write_diff_present
            and not (pre_task_diff_sha256 and post_task_diff_sha256)
        )
        or (
            pre_task_diff_sha256
            and post_task_diff_sha256
            and pre_task_diff_sha256 != post_task_diff_sha256
        )
        or _scope_audit_waiver_context(pre_audit or {})
        != _scope_audit_waiver_context(post_audit)
    )


def _scope_audit_waiver_context(
    audit: Mapping[str, Any],
) -> tuple[list[dict[str, str]], dict[str, str], list[str]]:
    """Project trusted live audit data without carrying patch bodies or atoms."""

    errors: list[str] = []
    actual_files = [str(item) for item in audit.get("actual_changed_files") or []]
    actual_file_set = set(actual_files)
    actual_diff = audit.get("actual_diff")
    if not isinstance(actual_diff, Mapping):
        actual_diff = {}
    raw_states = (
        actual_diff.get("task_changed_file_states")
        or actual_diff.get("current_file_states")
    )
    if not isinstance(raw_states, Mapping):
        raw_states = {}
    current_file_fingerprints: dict[str, str] = {}
    for file in actual_files:
        raw_state = raw_states.get(file)
        fingerprint = (
            str(raw_state.get("fingerprint") or "").strip()
            if isinstance(raw_state, Mapping)
            else ""
        )
        if not fingerprint:
            errors.append(f"current fingerprint missing for {file}")
            continue
        current_file_fingerprints[file] = fingerprint

    raw_receipts = audit.get("scope_audit_dirty_patch_waivers")
    if raw_receipts is None:
        raw_receipts = []
    if not isinstance(raw_receipts, list):
        return [], dict(sorted(current_file_fingerprints.items())), [
            *errors,
            "scope_audit_dirty_patch_waivers must be an array",
        ]
    receipts: list[dict[str, str]] = []
    receipt_files: set[str] = set()
    for index, raw in enumerate(raw_receipts, start=1):
        if not isinstance(raw, Mapping):
            errors.append(
                f"scope_audit_dirty_patch_waivers[{index}] must be an object"
            )
            continue
        receipt = {
            field: str(raw.get(field) or "").strip()
            for field in DIRTY_PATCH_WAIVER_FIELDS
        }
        missing = [field for field, value in receipt.items() if not value]
        if missing:
            errors.append(
                f"scope_audit_dirty_patch_waivers[{index}] missing fields: "
                + ", ".join(missing)
            )
            continue
        file = receipt["file"]
        if file in receipt_files:
            errors.append(f"duplicate dirty patch waiver for {file}")
            continue
        receipt_files.add(file)
        if receipt["decision"] != DIRTY_PATCH_WAIVER_DECISION:
            errors.append(f"dirty patch waiver for {file} has invalid decision")
        if file not in actual_file_set:
            errors.append(
                f"dirty patch waiver for {file} is not an actual changed file"
            )
        if (
            current_file_fingerprints.get(file)
            != receipt["current_fingerprint"]
        ):
            errors.append(
                f"dirty patch waiver current fingerprint mismatch for {file}"
            )
        receipts.append(receipt)
    receipts.sort(key=lambda item: item["file"])
    return receipts, dict(sorted(current_file_fingerprints.items())), errors


def _verification_context_sha256(payload: Mapping[str, Any]) -> str:
    base_sha256 = trusted_command_runner.verification_context_sha256(payload)
    route_binding = {
        "independent_review_required": payload.get("independent_review_required")
        is True,
        "independent_review_admission": deepcopy(
            payload.get("independent_review_admission")
        ),
        "route_review_admission_enforced": payload.get(
            "route_review_admission_enforced"
        )
        is True,
    }
    receipts = list(payload.get("dirty_patch_waivers") or [])
    current_file_fingerprints = dict(
        payload.get("current_file_fingerprints") or {}
    )
    errors = list(payload.get("dirty_patch_waiver_receipt_errors") or [])
    preexisting_ignored_files = sorted(
        {
            str(item).strip()
            for item in payload.get("preexisting_ignored_files") or []
            if isinstance(item, str) and item.strip()
        }
    )
    if (
        not receipts
        and not current_file_fingerprints
        and not errors
        and not preexisting_ignored_files
        and not any(
            key in payload
            for key in (
                "independent_review_required",
                "independent_review_admission",
                "route_review_admission_enforced",
            )
        )
    ):
        return base_sha256
    return trusted_command_runner.canonical_json_sha256(
        {
            "domain": "wuyong-verification-context-route-review-v3",
            "base_verification_context_sha256": base_sha256,
            "route_review_binding": route_binding,
            "dirty_patch_waivers": receipts,
            "current_file_fingerprints": current_file_fingerprints,
            "dirty_patch_waiver_receipt_errors": errors,
            "preexisting_ignored_files": preexisting_ignored_files,
        }
    )


def _route_admission_verification_binding(
    contract: Mapping[str, Any],
    repository_root: Path,
) -> dict[str, str]:
    """Bind Host route authority to one repository and serialized task contract."""

    canonical_root = repository_root.resolve(strict=True)
    contract_sha256 = trusted_command_runner.canonical_json_sha256(contract)
    repository_key = os.path.normcase(str(canonical_root))
    repository_identity = hashlib.sha256(
        ("wuyong-route-admission-repository-v1\0" + repository_key).encode("utf-8")
    ).hexdigest()
    scope_session_id = str(contract.get("scope_session_id") or "").strip()
    task_identity = scope_session_id or f"verification-contract:{contract_sha256}"
    return {
        "repository_root": str(canonical_root),
        "repository_identity": repository_identity,
        "task_identity": task_identity,
        "scope_session_id": scope_session_id,
        "verification_contract_sha256": contract_sha256,
    }


def host_route_admission_binding(
    contract_path: Path,
    repository_root: Path,
) -> dict[str, str]:
    """Host helper for issuing a capability before run-and-evaluate."""

    contract = _load_contract(contract_path.resolve(strict=True))
    return _route_admission_verification_binding(contract, repository_root)


def _apply_audit_to_payload(
    payload: dict[str, Any],
    audit: Mapping[str, Any],
) -> None:
    contract = audit.get("scope_contract")
    if not isinstance(contract, Mapping):
        contract = {}
    raw_expansion_authorizations = audit.get(
        "scope_audit_expansion_authorizations"
    )
    if not isinstance(raw_expansion_authorizations, list):
        raw_expansion_authorizations = []
    expansion_authorizations = [
        deepcopy(dict(item))
        for item in raw_expansion_authorizations
        if isinstance(item, Mapping)
    ]
    raw_path_authorizations = audit.get("scope_audit_path_authorizations")
    if not isinstance(raw_path_authorizations, list):
        raw_path_authorizations = []
    path_authorization_records = [
        deepcopy(dict(item))
        for item in raw_path_authorizations
        if isinstance(item, Mapping)
    ]
    (
        dirty_patch_waivers,
        current_file_fingerprints,
        dirty_patch_waiver_errors,
    ) = _scope_audit_waiver_context(audit)
    payload.update(
        {
            "scope_session_id": audit.get("scope_session_id", ""),
            "baseline_head_sha": audit.get("baseline_head_sha", ""),
            "baseline_dirty_snapshot_hash": audit.get(
                "baseline_dirty_snapshot_hash", ""
            ),
            "scope_contract_sha256": audit.get("scope_contract_sha256", ""),
            "case_sensitive": audit.get("case_sensitive", True),
            "actual_changed_files": list(audit.get("actual_changed_files") or []),
            "actual_diff_source": "git_scope_session",
            "task_diff_sha256": _task_diff_sha256(audit),
            "expected_write_paths": deepcopy(
                contract.get("expected_write_paths") or []
            ),
            "expected_write_roots": deepcopy(
                contract.get("expected_write_roots") or []
            ),
            "no_touch": deepcopy(contract.get("no_touch") or []),
            "preexisting_dirty_files": list(
                audit.get("preexisting_dirty_files") or []
            ),
            "preexisting_ignored_files": list(
                audit.get("preexisting_ignored_files") or []
            ),
            "authorized_dirty_files": deepcopy(
                contract.get("authorized_dirty_files") or []
            ),
            "authorized_dirty_file_reason": deepcopy(
                contract.get("authorized_dirty_file_reason") or {}
            ),
            "authorized_scope_expansions": [
                item["file"]
                for item in expansion_authorizations
                if isinstance(item.get("file"), str) and item["file"]
            ],
            "scope_expansion_authorizations": expansion_authorizations,
            "change_budget": deepcopy(contract.get("change_budget") or {}),
            "dirty_patch_preservation": deepcopy(
                audit.get("actual_diff", {}).get("dirty_patch_preservation") or {}
            ),
            "renamed_files": deepcopy(
                audit.get("actual_diff", {}).get("renamed_files") or []
            ),
            "path_authorizations": [
                item.get("file")
                for item in path_authorization_records
                if item.get("file")
            ],
            "path_authorization_records": path_authorization_records,
            "dirty_patch_waivers": dirty_patch_waivers,
            "current_file_fingerprints": current_file_fingerprints,
            "dirty_patch_waiver_receipt_errors": dirty_patch_waiver_errors,
        }
    )


def _issue_host_route_review_admission(
    gate: Any,
    payload: dict[str, Any],
    *,
    host_route_admission_capability: object | None,
    verification_binding: Mapping[str, Any],
) -> tuple[object | None, dict[str, Any]]:
    """Bind the Host route policy decision into the verification context."""

    payload["route_review_admission_enforced"] = True
    route_engine = _load_route_engine()
    consume_capability = getattr(route_engine, "_consume_host_route_admission", None)
    projection = (
        consume_capability(host_route_admission_capability, verification_binding)
        if callable(consume_capability)
        else None
    )
    serialized = payload.pop("serialized_independent_review_requirement", None)
    serialized_required = payload.get("independent_review_required") is True
    if isinstance(serialized, Mapping):
        serialized_required = serialized_required or serialized.get("required") is True
    if not isinstance(projection, Mapping):
        payload["independent_review_required"] = serialized_required
        payload["independent_review_admission"] = {
            "status": "missing",
            "authority": "missing",
            "serialized_upgrade_required": serialized_required,
        }
        return None, dict(payload["independent_review_admission"])

    canonical = deepcopy(dict(projection))
    host_required = canonical.get("required") is True
    if not isinstance(serialized, Mapping):
        payload["independent_review_required"] = host_required or serialized_required
        payload["independent_review_admission"] = canonical
        return None, {
            "status": "inconclusive",
            "authority": "serialized_projection_missing",
            "pass_eligible": False,
            "reasons": ["serialized_route_projection_missing"],
            "projection": canonical,
        }
    reasons: list[str] = []
    primary_goal = str(payload.get("primary_goal") or "")
    import hashlib

    if canonical.get("instruction_sha256") != hashlib.sha256(
        primary_goal.encode("utf-8")
    ).hexdigest():
        reasons.append("host_route_instruction_digest_mismatch")
    try:
        current_policy = route_engine._load_independent_review_policy()
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        reasons.append("host_route_policy_unavailable")
    else:
        if canonical.get("policy_schema_version") != current_policy.get(
            "schema_version"
        ):
            reasons.append("host_route_policy_version_mismatch")
        if canonical.get("policy_sha256") != current_policy.get("sha256"):
            reasons.append("host_route_policy_digest_mismatch")

    comparable_fields = (
        "primary_route_id",
        "policy_schema_version",
        "policy_sha256",
        "matched_trigger_ids",
        "policy_load_status",
        "policy_load_fail_closed_reason",
        "normalization_sources",
        "instruction_sha256",
    )
    for field in comparable_fields:
        if serialized.get(field) != canonical.get(field):
            reasons.append(f"serialized_route_projection_{field}_mismatch")
    serialized_projection_required = serialized.get("required") is True
    if serialized.get("required") != canonical.get("required") and not (
        host_required is False and serialized_projection_required is True
    ):
        reasons.append("serialized_route_projection_required_mismatch")

    effective_required = host_required or serialized_required
    canonical["required"] = effective_required
    sources = [
        str(item)
        for item in canonical.get("normalization_sources") or []
        if isinstance(item, str) and item
    ]
    sources.append("serialized_requirement_projection")
    if serialized_required and host_required is False:
        sources.append("serialized_contract_required_upgrade")
    canonical["normalization_sources"] = list(dict.fromkeys(sources))
    payload["independent_review_required"] = effective_required
    payload["independent_review_admission"] = canonical

    if reasons:
        return None, {
            "status": "inconclusive",
            "authority": "binding_mismatch",
            "pass_eligible": False,
            "reasons": sorted(set(reasons)),
            "projection": canonical,
        }
    gate_core = sys.modules.get(gate.evaluate_verification_gate.__module__)
    issue_capability = getattr(
        gate_core,
        "_issue_route_review_admission_capability",
        None,
    )
    if not callable(issue_capability):
        return None, {
            "status": "inconclusive",
            "authority": "issuer_unavailable",
            "pass_eligible": False,
            "reasons": ["route_review_admission_issuer_unavailable"],
            "projection": canonical,
        }
    try:
        capability = issue_capability(payload, canonical)
    except (TypeError, ValueError) as exc:
        return None, {
            "status": "inconclusive",
            "authority": "issue_failed",
            "pass_eligible": False,
            "reasons": [f"route_review_admission_issue_failed:{exc}"],
            "projection": canonical,
        }
    return capability, {
        "status": "pass",
        "authority": "trusted_in_process_host_route",
        "pass_eligible": True,
        "reasons": [],
        "projection": canonical,
    }


def _issue_host_independent_review_capability(
    gate: Any,
    payload: Mapping[str, Any],
    repository_root: Path,
    *,
    host_review_registry: object | None,
    host_review_verifier: object | None,
    host_review_receipt: object | None,
    host_review_result: Mapping[str, Any] | None,
) -> tuple[object | None, dict[str, Any]]:
    if payload.get("independent_review_required") is not True:
        return None, {
            "status": "not_required",
            "pass_eligible": True,
            "authority": "not_required",
            "reasons": [],
        }
    reasons: list[str] = []
    if host_review_registry is None:
        reasons.append("host_review_registry_missing")
    if host_review_verifier is None:
        reasons.append("host_review_verifier_missing")
    if host_review_receipt is None:
        reasons.append("host_review_receipt_missing")
    if not isinstance(host_review_result, Mapping):
        reasons.append("host_review_result_missing")
    elif str(host_review_result.get("status") or "").strip().lower() != "pass":
        reasons.append("host_review_result_not_pass")
    if reasons:
        return None, {
            "status": "inconclusive",
            "pass_eligible": False,
            "authority": "missing",
            "reasons": sorted(set(reasons)),
        }

    provenance, review_bundle = _load_review_modules()
    if not isinstance(host_review_registry, provenance.HostReviewRegistry):
        reasons.append("host_review_registry_untrusted")
        registration = None
    else:
        registration = provenance._registered_host_verifier(
            host_review_verifier,
            host_review_registry,
        )
        if registration is None:
            reasons.append("host_review_verifier_not_registered")
    if registration is not None:
        artifact_root = registration.canonical_artifact_root
        if not _inside(artifact_root, repository_root):
            reasons.append("host_review_artifact_root_outside_repository")
        else:
            relative = artifact_root.relative_to(repository_root)
            if not relative.parts or relative.parts[0].casefold() != "codex_artifact":
                reasons.append("host_review_artifact_root_not_codex_artifact")
    if reasons:
        return None, {
            "status": "inconclusive",
            "pass_eligible": False,
            "authority": "untrusted",
            "reasons": sorted(set(reasons)),
        }

    canonical_root, repository_identity, project_slug = (
        review_bundle.canonical_repository_bindings(repository_root)
    )
    scope_session_id = str(payload.get("scope_session_id") or "").strip()
    task_diff_sha256 = str(payload.get("task_diff_sha256") or "").strip().lower()
    diff_evidence = review_bundle.build_diff_evidence(
        canonical_root,
        {"kind": "local"},
        authoritative_task_diff_sha256=task_diff_sha256,
    )
    changed_files = tuple(diff_evidence.get("changed_files") or ())
    if set(changed_files) != set(payload.get("actual_changed_files") or ()):
        reasons.append("host_review_changed_files_mismatch")
    expected_registration = {
        "repository_root": canonical_root,
        "repository_identity": repository_identity,
        "project_slug": project_slug,
        "task_identity": scope_session_id,
        "scope_session_id": scope_session_id,
    }
    for field, expected in expected_registration.items():
        if getattr(registration, field) != expected:
            reasons.append(f"host_review_registry_{field}_mismatch")
    if reasons:
        return None, {
            "status": "inconclusive",
            "pass_eligible": False,
            "authority": "binding_mismatch",
            "reasons": sorted(set(reasons)),
        }

    bindings = provenance.ExpectedIndependentReviewBindings(
        repository_root=canonical_root,
        repository_identity=repository_identity,
        project_slug=project_slug,
        task_identity=scope_session_id,
        scope_session_id=scope_session_id,
        git_diff_sha256=str(diff_evidence.get("git_diff_sha256") or ""),
        task_diff_sha256=task_diff_sha256,
        changed_files=changed_files,
        review_result_sha256=provenance.review_result_sha256(host_review_result),
        review_status="pass",
    )
    try:
        trusted_context = host_review_verifier.verify_and_issue_context(
            host_review_receipt,
            bindings,
        )
        validation = provenance.validate_trusted_independent_review_context(
            trusted_context,
            required=True,
            expected_git_diff_sha256=bindings.git_diff_sha256,
            expected_task_diff_sha256=bindings.task_diff_sha256,
            expected_scope_session_id=bindings.scope_session_id,
            expected_changed_files=bindings.changed_files,
            expected_review_result_sha256=bindings.review_result_sha256,
            expected_review_status=bindings.review_status,
            expected_repository_root=bindings.repository_root,
            expected_repository_identity=bindings.repository_identity,
            expected_project_slug=bindings.project_slug,
            expected_task_identity=bindings.task_identity,
            expected_artifact_root=registration.canonical_artifact_root,
        )
    except (AttributeError, OSError, TypeError, ValueError) as exc:
        return None, {
            "status": "inconclusive",
            "pass_eligible": False,
            "authority": "host_verification_failed",
            "reasons": [f"host_review_verification_failed:{exc}"],
        }
    gate_core = sys.modules.get(gate.evaluate_verification_gate.__module__)
    issue_capability = getattr(
        gate_core,
        "_issue_independent_review_capability",
        None,
    )
    if not callable(issue_capability) or validation.get("pass_eligible") is not True:
        return None, dict(validation)
    try:
        capability = issue_capability(payload, validation)
    except (TypeError, ValueError) as exc:
        return None, {
            **dict(validation),
            "status": "inconclusive",
            "pass_eligible": False,
            "reasons": [f"independent_review_capability_issue_failed:{exc}"],
        }
    return capability, dict(validation)


def _execute(
    contract: dict[str, Any],
    repository_root: Path,
    cwd: Path,
    evidence_root: Path,
    *,
    route_admission_verification_binding: Mapping[str, Any],
    host_route_admission_capability: object | None = None,
    host_review_registry: object | None = None,
    host_review_verifier: object | None = None,
    host_review_receipt: object | None = None,
    host_review_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    gate = _load_gate()
    specs = _execution_specs(contract)
    payload = _gate_payload(contract)
    payload["repository_root"] = str(repository_root)
    session_id = str(payload.get("scope_session_id") or "")
    auto_session = False
    if not session_id:
        if payload["claimed_changed_files"]:
            snapshot = gate.scope_guard.git_scope.capture_git_snapshot(
                repository_root
            )
            if snapshot.get("scope_baseline_status") != "available":
                return _scope_unverified_result(
                    "non_git_changed_files_cannot_be_verified",
                    snapshot,
                )
            return _scope_blocked_result("scope_session_required_for_changed_files")
        created = gate.scope_guard.create_session(
            repository_root,
            {
                "primary_goal": payload["primary_goal"] or "read-only verification",
                "acceptance": payload["acceptance_criteria"],
                "expected_write_paths": [],
                "no_touch": [],
                "change_budget": {
                    "expected_files": [],
                    "expected_module_roots": [],
                    "expected_module_count": 0,
                    "material_expansion_signals": [],
                },
            },
        )
        if created.get("scope_baseline_status") == "available":
            session_id = str(created["scope_session_id"])
            payload["scope_session_id"] = session_id
            payload["scope_contract_sha256"] = created["scope_contract_sha256"]
            auto_session = True
        else:
            payload["actual_changed_files"] = []
            payload["actual_diff_source"] = "non_git_read_only"
    pre_audit: dict[str, Any] | None = None
    if session_id:
        pre_audit = gate.scope_guard.audit_diff(
            session_id,
            claimed_changed_files=list(payload["claimed_changed_files"]),
            change_scope_map=list(payload["change_scope_map"]),
            scope_contract_sha256=str(payload.get("scope_contract_sha256") or ""),
            phase="pre_verification",
        )
        if pre_audit.get("status") != "in_scope":
            return _scope_blocked_result(
                str(pre_audit.get("reason") or "scope_audit_failed"),
                pre_audit,
            )
        _apply_audit_to_payload(payload, pre_audit)
        if payload.get("dirty_patch_waiver_receipt_errors"):
            result = _scope_blocked_result(
                "dirty_patch_waiver_receipt_mismatch",
                pre_audit,
            )
            result["dirty_patch_waivers"] = list(
                payload.get("dirty_patch_waivers") or []
            )
            result["current_file_fingerprints"] = dict(
                payload.get("current_file_fingerprints") or {}
            )
            return result
        if payload["actual_changed_files"] and not payload["task_diff_sha256"]:
            return _scope_blocked_result(
                "task_diff_fingerprint_required",
                pre_audit,
            )
    (
        route_review_admission_capability,
        route_review_admission_validation,
    ) = _issue_host_route_review_admission(
        gate,
        payload,
        host_route_admission_capability=host_route_admission_capability,
        verification_binding=route_admission_verification_binding,
    )
    context_sha256 = _verification_context_sha256(payload)
    (
        independent_review_capability,
        independent_review_validation,
    ) = _issue_host_independent_review_capability(
        gate,
        payload,
        repository_root,
        host_review_registry=host_review_registry,
        host_review_verifier=host_review_verifier,
        host_review_receipt=host_review_receipt,
        host_review_result=host_review_result,
    )
    live_scope_audit_capability: object | None = None
    if payload.get("dirty_patch_waivers"):
        gate_core = sys.modules.get(gate.evaluate_verification_gate.__module__)
        issue_capability = getattr(
            gate_core,
            "_issue_live_scope_audit_capability",
            None,
        )
        if not callable(issue_capability):
            return _scope_blocked_result(
                "dirty_patch_waiver_live_audit_capability_unavailable",
                pre_audit,
            )
        try:
            live_scope_audit_capability = issue_capability(pre_audit, payload)
        except (TypeError, ValueError) as exc:
            result = _scope_blocked_result(
                "dirty_patch_waiver_live_audit_required",
                pre_audit,
            )
            result["detail"] = str(exc)
            return result
    capabilities: dict[str, object] = {}
    for spec in specs:
        safe_argv = _validate_verification_argv(
            spec["argv"],
            cwd,
            repository_root,
        )
        run = gate.trusted_runner.run_trusted_command(
            verification_context_sha256_value=context_sha256,
            command_id=spec["id"],
            command=safe_argv,
            cwd=cwd,
            evidence_root=evidence_root,
            evidence_id=spec["evidence_id"],
            oracle=spec["oracle"],
            timeout_seconds=spec["timeout_seconds"],
        )
        payload["command_results"].append(run.command_result)
        payload["evidence"].append(run.evidence)
        capabilities[spec["id"]] = run.capability
    if session_id:
        post_audit = gate.scope_guard.audit_diff(
            session_id,
            claimed_changed_files=list(payload["claimed_changed_files"]),
            change_scope_map=list(payload["change_scope_map"]),
            scope_contract_sha256=str(payload.get("scope_contract_sha256") or ""),
            phase="post_verification",
        )
        pre_files = list((pre_audit or {}).get("actual_changed_files") or [])
        post_files = list(post_audit.get("actual_changed_files") or [])
        pre_task_diff_sha256 = _task_diff_sha256(pre_audit)
        post_task_diff_sha256 = _task_diff_sha256(post_audit)
        if _verification_command_modified_scope(pre_audit, post_audit):
            result = _scope_blocked_result(
                "verification_command_modified_scope",
                post_audit,
            )
            result["pre_verification_actual_changed_files"] = pre_files
            result["post_verification_actual_changed_files"] = post_files
            result["pre_verification_task_diff_sha256"] = pre_task_diff_sha256
            result["post_verification_task_diff_sha256"] = post_task_diff_sha256
            return result
    result = gate.evaluate_verification_gate(
        payload,
        trusted_capabilities=capabilities,
        live_scope_audit_capability=live_scope_audit_capability,
        independent_review_capability=independent_review_capability,
        route_review_admission_capability=route_review_admission_capability,
    )
    result["route_review_admission_validation"] = (
        route_review_admission_validation
    )
    result["independent_review_provenance"] = independent_review_validation
    result["status"] = result["completion_decision"].upper()
    if payload.get("task_diff_sha256"):
        result["task_diff_sha256"] = payload["task_diff_sha256"]
    if auto_session:
        result["scope_session_lifecycle"] = "temporary-closed"
    return result

def run_and_evaluate(
    contract_path: Path,
    repository_root: Path,
    cwd: Path,
    evidence_root: Path | None = None,
    artifact_root: Path | None = None,
    *,
    host_route_admission_capability: object | None = None,
    host_review_registry: object | None = None,
    host_review_verifier: object | None = None,
    host_review_receipt: object | None = None,
    host_review_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run all planned argv and evaluate their live capabilities in one process."""

    resolved_contract = contract_path.resolve(strict=True)
    resolved_repository_root = repository_root.resolve(strict=True)
    if not resolved_repository_root.is_dir():
        raise VerificationRuntimeError(
            "repository_root must be an existing directory"
        )
    resolved_cwd = cwd.resolve(strict=True)
    if not resolved_cwd.is_dir():
        raise VerificationRuntimeError("cwd must be an existing directory")
    if not _inside(resolved_cwd, resolved_repository_root):
        raise VerificationRuntimeError("cwd must be inside repository_root")
    contract = _load_contract(resolved_contract)
    route_admission_verification_binding = _route_admission_verification_binding(
        contract,
        resolved_repository_root,
    )
    if evidence_root is not None:
        if artifact_root is None:
            raise VerificationRuntimeError(
                "persistent evidence requires --artifact-root"
            )
        resolved_artifact_root = artifact_root.resolve(strict=False)
        resolved_evidence_root = evidence_root.resolve(strict=False)
        try:
            artifact_relative = resolved_artifact_root.relative_to(
                resolved_repository_root
            )
        except ValueError as exc:
            raise VerificationRuntimeError(
                "artifact_root must be inside repository_root/codex_artifact"
            ) from exc
        if (
            not artifact_relative.parts
            or artifact_relative.parts[0].casefold() != "codex_artifact"
        ):
            raise VerificationRuntimeError(
                "artifact_root must be inside repository_root/codex_artifact"
            )
        try:
            resolved_evidence_root.relative_to(resolved_artifact_root)
        except ValueError as exc:
            raise VerificationRuntimeError(
                "evidence_root must be inside artifact_root"
            ) from exc
        resolved_evidence_root.mkdir(parents=True, exist_ok=True)
        result = _execute(
            contract,
            resolved_repository_root,
            resolved_cwd,
            resolved_evidence_root,
            route_admission_verification_binding=route_admission_verification_binding,
            host_route_admission_capability=host_route_admission_capability,
            host_review_registry=host_review_registry,
            host_review_verifier=host_review_verifier,
            host_review_receipt=host_review_receipt,
            host_review_result=host_review_result,
        )
        result["evidence_lifecycle"] = "retained"
        return result
    with tempfile.TemporaryDirectory(prefix="wuyong-verification-") as temporary:
        result = _execute(
            contract,
            resolved_repository_root,
            resolved_cwd,
            Path(temporary),
            route_admission_verification_binding=route_admission_verification_binding,
            host_route_admission_capability=host_route_admission_capability,
            host_review_registry=host_review_registry,
            host_review_verifier=host_review_verifier,
            host_review_receipt=host_review_receipt,
            host_review_result=host_review_result,
        )
    _mark_temporary_evidence_cleaned(result)
    return result
