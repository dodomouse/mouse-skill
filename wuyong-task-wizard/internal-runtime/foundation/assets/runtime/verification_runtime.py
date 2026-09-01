"""Single-process production entry for trusted verification execution."""

from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Callable, Mapping

import trusted_command_runner

VERIFICATION_GATE_PATH = Path(__file__).resolve().with_name(
    "verification_gate_runtime.py"
)
MAX_TIMEOUT_SECONDS = 3600.0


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


_FIXED_SOURCE_ADAPTER_ARGUMENTS = {
    Path("scripts") / "build_skill_capability_registry_source_adapter.py.source": {
        ("--check",),
        ("--check", "--format", "json"),
    },
    Path("scripts") / "sync_skill_capabilities_source_adapter.py.source": {
        ("--check",),
    },
    Path("scripts") / "validate_skill_capabilities_source_adapter.py.source": {
        (),
        ("--schema",),
        ("--sync",),
    },
}
_LEGACY_CAPABILITY_CLIS = {
    Path("scripts") / "build_skill_capability_registry.py",
    Path("scripts") / "sync_skill_capabilities.py",
    Path("scripts") / "validate_skill_capabilities.py",
}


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
    simple_flags = {
        "-B",
        "-E",
        "-I",
        "-P",
        "-S",
        "-s",
        "-u",
        "-v",
        "-x",
        "-3",
    }
    while position < len(argv):
        option = argv[position]
        if option in simple_flags:
            position += 1
            continue
        if option == "-X":
            if position + 1 >= len(argv) or argv[position + 1] != "utf8":
                raise VerificationRuntimeError(
                    "python verification permits only the paired -X utf8 option"
                )
            position += 2
            continue
        if option.startswith("-X"):
            raise VerificationRuntimeError(
                "python verification permits only the paired -X utf8 option"
            )
        break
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
    if not _inside(resolved_script, repository_root):
        raise VerificationRuntimeError(
            "python verification script must be a verifier inside repository_root"
        )
    relative_script = resolved_script.relative_to(repository_root)
    if relative_script in _LEGACY_CAPABILITY_CLIS:
        raise VerificationRuntimeError(
            "capability verification must use the fixed canonical source adapter"
        )
    ordinary_verifier = (
        resolved_script.suffix.casefold() == ".py"
        and _script_is_verifier(relative_script)
    )
    allowed_adapter_arguments = _FIXED_SOURCE_ADAPTER_ARGUMENTS.get(relative_script)
    fixed_source_adapter = allowed_adapter_arguments is not None
    if not (ordinary_verifier or fixed_source_adapter):
        raise VerificationRuntimeError(
            "python verification script must be a verifier inside repository_root"
        )
    if fixed_source_adapter:
        adapter_arguments = tuple(argv[position + 1 :])
        if adapter_arguments not in allowed_adapter_arguments:
            raise VerificationRuntimeError(
                "capability source adapter permits only its fixed read-only arguments"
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
        elif oracle_type == "exit_code":
            _unknown_fields(
                oracle,
                {"type"},
                f"commands[{index}].oracle",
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
            "verification_generated_paths",
            "change_scope_map",
            "independent_review_recommended",
            "independent_review_mandatory",
            "independent_review_evidence",
            "verification_subjects",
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
            {"id", "criterion", "status", "command_ids", "evidence_ids", "subject_ids"},
            f"acceptance_criteria[{index}]",
        )
        if not all(key in criterion for key in ("id", "criterion", "status")):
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
        for field in ("command_ids", "evidence_ids", "subject_ids"):
            value = criterion.get(field, [])
            if (
                not isinstance(value, list)
                or not all(isinstance(item, str) and item.strip() for item in value)
                or len(value) != len(set(value))
            ):
                raise VerificationRuntimeError(
                    f"acceptance_criteria[{index}].{field} must be a unique string array"
                )
    for field in (
        "claimed_changed_files",
        "changed_files",
        "allowed_paths",
        "expected_write_paths",
        "no_touch",
        "verification_generated_paths",
    ):
        value = contract.get(field, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise VerificationRuntimeError(f"{field} must be a string array")
    change_scope_map = contract.get("change_scope_map", [])
    if not isinstance(change_scope_map, list) or not all(
        isinstance(item, Mapping) for item in change_scope_map
    ):
        raise VerificationRuntimeError("change_scope_map must be an object array")
    independent_review_recommended = contract.get(
        "independent_review_recommended", False
    )
    if type(independent_review_recommended) is not bool:
        raise VerificationRuntimeError(
            "independent_review_recommended must be boolean"
        )
    independent_review_mandatory = contract.get(
        "independent_review_mandatory", False
    )
    if type(independent_review_mandatory) is not bool:
        raise VerificationRuntimeError(
            "independent_review_mandatory must be boolean"
        )
    review_evidence = contract.get("independent_review_evidence")
    if review_evidence is not None and not isinstance(review_evidence, Mapping):
        raise VerificationRuntimeError(
            "independent_review_evidence must be an object"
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
    raw_subjects = contract.get("verification_subjects") or []
    if not isinstance(raw_subjects, list):
        raise VerificationRuntimeError("verification_subjects must be an object array")
    subjects: list[dict[str, Any]] = []
    seen_work_units: set[tuple[str, str, str]] = set()
    for index, raw_subject in enumerate(raw_subjects, start=1):
        if not isinstance(raw_subject, Mapping):
            raise VerificationRuntimeError(
                f"verification_subjects[{index}] must be an object"
            )
        _unknown_fields(
            raw_subject,
            {"subject_id", "workflow_id", "run_id", "work_unit_id", "result_sha256", "artifacts"},
            f"verification_subjects[{index}]",
        )
        required = ("workflow_id", "run_id", "work_unit_id", "result_sha256", "artifacts")
        if not all(field in raw_subject for field in required):
            raise VerificationRuntimeError(
                f"verification_subjects[{index}] is missing required fields"
            )
        workflow_id = str(raw_subject["workflow_id"])
        run_id = str(raw_subject["run_id"])
        work_unit_id = str(raw_subject["work_unit_id"])
        result_sha256 = str(raw_subject["result_sha256"]).lower()
        if not all(value and len(value) <= 256 for value in (workflow_id, run_id, work_unit_id)):
            raise VerificationRuntimeError(
                f"verification_subjects[{index}] identity is invalid"
            )
        if len(result_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in result_sha256
        ):
            raise VerificationRuntimeError(
                f"verification_subjects[{index}].result_sha256 is invalid"
            )
        identity = (workflow_id, run_id, work_unit_id)
        if identity in seen_work_units:
            raise VerificationRuntimeError("verification_subjects contains a duplicate WorkUnit")
        seen_work_units.add(identity)
        raw_artifacts = raw_subject["artifacts"]
        if not isinstance(raw_artifacts, list):
            raise VerificationRuntimeError(
                f"verification_subjects[{index}].artifacts must be an object array"
            )
        artifacts: list[dict[str, str]] = []
        seen_artifacts: set[str] = set()
        for artifact_index, raw_artifact in enumerate(raw_artifacts, start=1):
            if not isinstance(raw_artifact, Mapping) or set(raw_artifact) != {
                "artifact_id", "sha256"
            }:
                raise VerificationRuntimeError(
                    f"verification_subjects[{index}].artifacts[{artifact_index}] is invalid"
                )
            artifact_id = str(raw_artifact["artifact_id"])
            artifact_sha256 = str(raw_artifact["sha256"]).lower()
            if not artifact_id or len(artifact_id) > 256 or artifact_id in seen_artifacts:
                raise VerificationRuntimeError(
                    f"verification_subjects[{index}] has an invalid or duplicate Artifact"
                )
            if len(artifact_sha256) != 64 or any(
                character not in "0123456789abcdef" for character in artifact_sha256
            ):
                raise VerificationRuntimeError(
                    f"verification_subjects[{index}] Artifact digest is invalid"
                )
            seen_artifacts.add(artifact_id)
            artifacts.append({"artifact_id": artifact_id, "sha256": artifact_sha256})
        subject = {
                "workflow_id": workflow_id,
                "run_id": run_id,
                "work_unit_id": work_unit_id,
                "result_sha256": result_sha256,
                "artifacts": sorted(artifacts, key=lambda item: item["artifact_id"]),
        }
        subject["subject_id"] = (
            "managed-subject:"
            + trusted_command_runner.canonical_json_sha256(subject)
        )
        if raw_subject.get("subject_id") not in {None, subject["subject_id"]}:
            raise VerificationRuntimeError(
                f"verification_subjects[{index}].subject_id does not match its canonical material"
            )
        subjects.append(subject)
    subjects.sort(key=lambda item: (item["workflow_id"], item["run_id"], item["work_unit_id"]))
    payload = {
        "acceptance_criteria": [
            {
                **deepcopy(dict(criterion)),
                "command_ids": deepcopy(criterion.get("command_ids") or []),
                "evidence_ids": deepcopy(criterion.get("evidence_ids") or []),
                "subject_ids": deepcopy(criterion.get("subject_ids") or []),
            }
            for criterion in criteria
        ],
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
        "change_scope_map": deepcopy(change_scope_map),
        "independent_review_recommended": independent_review_recommended,
        "independent_review_mandatory": independent_review_mandatory,
        "independent_review_evidence": deepcopy(review_evidence or {}),
        "verification_subjects": subjects,
    }
    subject_ids = {item["subject_id"] for item in subjects}
    for criterion in payload["acceptance_criteria"]:
        if len(subjects) == 1 and not criterion["subject_ids"]:
            criterion["subject_ids"] = sorted(subject_ids)
        elif len(subjects) > 1 and not criterion["subject_ids"]:
            raise VerificationRuntimeError(
                "each criterion must select verification subjects when more than one exists"
            )
        unknown = set(criterion["subject_ids"]) - subject_ids
        if unknown:
            raise VerificationRuntimeError(
                "acceptance criterion references an unknown verification subject"
            )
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


def _ephemeral_snapshot_changed(
    baseline: Mapping[str, Any],
    current: Mapping[str, Any],
) -> bool:
    """Compare the mode-bound evidence that makes an ephemeral run read-only."""

    baseline_mode = str(baseline.get("workspace_mode") or "git")
    current_mode = str(current.get("workspace_mode") or "git")
    if current_mode != baseline_mode:
        return True
    if baseline_mode == "filesystem":
        baseline_states = baseline.get("file_states")
        current_states = current.get("file_states")
        if not isinstance(baseline_states, Mapping) or not isinstance(
            current_states, Mapping
        ):
            return True
        return trusted_command_runner.canonical_json_sha256(
            baseline_states
        ) != trusted_command_runner.canonical_json_sha256(current_states)
    return bool(
        current.get("preexisting_dirty_files")
        or current.get("head_sha") != baseline.get("head_sha")
        or current.get("branch") != baseline.get("branch")
    )


def _verification_scope_changed(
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
    )


def _verification_change_classification(
    pre_audit: Mapping[str, Any] | None,
    post_audit: Mapping[str, Any],
) -> dict[str, Any]:
    """Classify verification-produced diff changes before a bounded stable rerun."""

    pre_files = set((pre_audit or {}).get("actual_changed_files") or [])
    post_files = set(post_audit.get("actual_changed_files") or [])
    candidates = sorted(post_files | (pre_files - post_files))
    file_results = {
        str(item.get("file") or ""): dict(item)
        for item in post_audit.get("file_results") or []
        if isinstance(item, Mapping) and str(item.get("file") or "")
    }
    volatile_roots = {
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        "build",
        "coverage",
        "dist",
        "tmp",
    }
    generated_names = {
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
    }
    source_suffixes = {
        ".c", ".cc", ".cpp", ".cs", ".go", ".h", ".hpp", ".java",
        ".js", ".jsx", ".kt", ".php", ".py", ".rb", ".rs", ".swift",
        ".ts", ".tsx",
    }
    categories: dict[str, list[str]] = {
        "generated_or_tool_output": [],
        "volatile_output": [],
        "source_or_test_change": [],
        "removed_by_verification": [],
        "blocking_scope_risk": [],
    }
    blocking_reasons: list[str] = []
    for path in candidates:
        normalized = path.replace("\\", "/")
        parts = [part.casefold() for part in normalized.split("/") if part]
        result = file_results.get(path, {})
        classification = str(
            result.get("classification") or result.get("scope_classification") or ""
        ).casefold()
        reason = str(result.get("reason") or result.get("status") or "").casefold()
        if classification == "unrelated_change" or any(
            marker in reason
            for marker in (
                "no_touch_violation",
                "outside_repository",
                "repository_boundary_violation",
                "unrelated_change",
            )
        ):
            categories["blocking_scope_risk"].append(path)
            blocking_reasons.append(reason or classification)
        elif path in pre_files and path not in post_files:
            categories["removed_by_verification"].append(path)
        elif any(part in volatile_roots for part in parts) or normalized.casefold().endswith(
            (".coverage", ".tmp", ".log", ".pyc")
        ):
            categories["volatile_output"].append(path)
        elif (
            classification == "generated_or_tool_output"
            or Path(normalized).name.casefold() in generated_names
            or (
                (
                    "snapshot" in Path(normalized).name.casefold()
                    or "golden" in Path(normalized).name.casefold()
                )
                and Path(normalized).suffix.casefold() not in source_suffixes
            )
        ):
            categories["generated_or_tool_output"].append(path)
        else:
            categories["source_or_test_change"].append(path)
    return {
        "status": "blocked" if categories["blocking_scope_risk"] else "classified",
        "categories": categories,
        "blocking_reasons": sorted(set(blocking_reasons)),
    }


def _posthoc_verification_scope_map(
    contract: Mapping[str, Any],
    pre_audit: Mapping[str, Any] | None,
    blocked_audit: Mapping[str, Any],
    current_map: list[Mapping[str, Any]],
) -> list[dict[str, Any]] | None:
    """Map only clearly verification-produced outputs, then let Scope audit again."""

    if str(blocked_audit.get("reason") or "") != "unrelated_change":
        return None
    if blocked_audit.get("no_touch_files") or blocked_audit.get("excluded_files"):
        return None
    pre_files = set((pre_audit or {}).get("actual_changed_files") or [])
    post_files = set(blocked_audit.get("actual_changed_files") or [])
    blocked_files = set(blocked_audit.get("blocked_files") or [])
    new_blocked = blocked_files - pre_files
    if not new_blocked or new_blocked != blocked_files or not new_blocked <= post_files:
        return None
    declared = {
        str(item).replace("\\", "/").strip()
        for item in contract.get("verification_generated_paths") or []
        if isinstance(item, str) and item.strip()
    }
    volatile_roots = {
        ".mypy_cache", ".pytest_cache", ".ruff_cache", "__pycache__",
        "build", "coverage", "dist", "tmp",
    }
    source_suffixes = {
        ".c", ".cc", ".cpp", ".cs", ".go", ".h", ".hpp", ".java",
        ".js", ".jsx", ".kt", ".php", ".py", ".rb", ".rs", ".swift",
        ".ts", ".tsx",
    }
    mapped = [dict(item) for item in current_map if isinstance(item, Mapping)]
    mapped_files = {str(item.get("file") or "").replace("\\", "/") for item in mapped}
    for path in sorted(new_blocked):
        normalized = path.replace("\\", "/")
        name = Path(normalized).name.casefold()
        parts = {part.casefold() for part in normalized.split("/") if part}
        explicit = normalized in declared
        source_file = Path(name).suffix.casefold() in source_suffixes
        narrow_generated_name = (
            ("snapshot" in name or "golden" in name)
            and not source_file
        )
        volatile = bool(parts & volatile_roots) or name.endswith(
            (".coverage", ".log", ".pyc", ".tmp")
        )
        # A serialized generated-path hint is not sufficient provenance for
        # source code. Generated source must already have an explicit Scope
        # mapping (for example required_support with generator provenance).
        if source_file or not (explicit or narrow_generated_name or volatile):
            return None
        if normalized not in mapped_files:
            mapped.append(
                {
                    "file": normalized,
                    "reason": "generated_or_tool_output",
                    "rationale": (
                        "verification command declared this generated output"
                        if explicit
                        else "verification command created a narrow snapshot/golden/volatile output"
                    ),
                    "mapping_source": "automatic_final_audit",
                }
            )
            mapped_files.add(normalized)
    return mapped


def _verification_context_sha256(payload: Mapping[str, Any]) -> str:
    base_sha256 = trusted_command_runner.verification_context_sha256(payload)
    preexisting_ignored_files = sorted(
        {
            str(item).strip()
            for item in payload.get("preexisting_ignored_files") or []
            if isinstance(item, str) and item.strip()
        }
    )
    if not preexisting_ignored_files:
        return base_sha256
    return trusted_command_runner.canonical_json_sha256(
        {
            "domain": "wuyong-verification-context-v4",
            "base_verification_context_sha256": base_sha256,
            "preexisting_ignored_files": preexisting_ignored_files,
        }
    )


def _apply_audit_to_payload(
    payload: dict[str, Any],
    audit: Mapping[str, Any],
) -> None:
    contract = audit.get("scope_contract")
    if not isinstance(contract, Mapping):
        contract = {}
    workspace_mode = str(audit.get("workspace_mode") or "git")
    actual_diff_source = (
        "filesystem_scope_session"
        if workspace_mode == "filesystem"
        else "git_scope_session"
    )
    payload.update(
        {
            # Verification Gate consumes this canonical Scope result directly.
            # The projected fields below remain the command-context binding and
            # backwards-compatible standalone Gate input.
            "final_scope_audit": dict(audit),
            "scope_session_id": audit.get("scope_session_id", ""),
            "baseline_head_sha": audit.get("baseline_head_sha", ""),
            "baseline_dirty_snapshot_hash": audit.get(
                "baseline_dirty_snapshot_hash", ""
            ),
            "scope_contract_sha256": audit.get("scope_contract_sha256", ""),
            "case_sensitive": audit.get("case_sensitive", True),
            "actual_changed_files": list(audit.get("actual_changed_files") or []),
            "actual_diff_source": actual_diff_source,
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
            "renamed_files": deepcopy(
                audit.get("actual_diff", {}).get("renamed_files") or []
            ),
        }
    )


def _execute(
    contract: dict[str, Any],
    repository_root: Path,
    cwd: Path,
    evidence_root: Path,
    *,
    trusted_review_receipt_resolver: Callable[[str], Any] | None = None,
    trusted_task_identity_ref: str = "",
    trusted_implementer_identity_ref: str = "",
) -> dict[str, Any]:
    gate = _load_gate()
    specs = _execution_specs(contract)
    payload = _gate_payload(contract)
    payload["repository_root"] = str(repository_root)
    session_id = str(payload.get("scope_session_id") or "")
    ephemeral_baseline: dict[str, Any] | None = None

    def audit_scope(phase: str) -> dict[str, Any]:
        return gate.scope_guard.audit_diff(
            session_id,
            claimed_changed_files=list(payload["claimed_changed_files"]),
            change_scope_map=list(payload["change_scope_map"]),
            scope_contract_sha256=str(payload.get("scope_contract_sha256") or ""),
            phase=phase,
            expected_repository_root=repository_root,
            expected_primary_goal=str(payload.get("primary_goal") or ""),
            expected_acceptance_criteria=list(payload["acceptance_criteria"]),
            require_verification_binding=True,
        )

    def reclassify_scope(
        prior_audit: Mapping[str, Any],
        phase: str,
    ) -> dict[str, Any]:
        reclassify = getattr(gate.scope_guard, "reclassify_audit", None)
        if callable(reclassify):
            return reclassify(
                session_id,
                prior_audit,
                claimed_changed_files=list(payload["claimed_changed_files"]),
                change_scope_map=list(payload["change_scope_map"]),
                scope_contract_sha256=str(
                    payload.get("scope_contract_sha256") or ""
                ),
                phase=phase,
                expected_repository_root=repository_root,
                expected_primary_goal=str(payload.get("primary_goal") or ""),
                expected_acceptance_criteria=list(payload["acceptance_criteria"]),
                require_verification_binding=True,
            )
        # Older deployed Scope runtimes have no pure reclassification entry.
        # Preserve their behavior while current runtimes reuse the bound diff.
        return audit_scope(phase)

    if not session_id:
        snapshot = gate.scope_guard.git_scope.capture_git_snapshot(
            repository_root
        )
        if payload["claimed_changed_files"]:
            if snapshot.get("scope_baseline_status") != "available":
                return _scope_unverified_result(
                    "non_git_changed_files_cannot_be_verified",
                    snapshot,
                )
            return _scope_blocked_result("scope_session_required_for_changed_files")
        if snapshot.get("scope_baseline_status") == "available":
            if snapshot.get("preexisting_dirty_files"):
                missing = _scope_unverified_result(
                    "scope_session_missing_for_dirty_workspace",
                    snapshot,
                )
                missing["scope_session_lifecycle"] = "missing-pre-task-scope"
                return missing
            ephemeral_baseline = dict(snapshot)
            workspace_mode = str(snapshot.get("workspace_mode") or "git")
            payload.update(
                {
                    "actual_changed_files": [],
                    "actual_diff_source": f"{workspace_mode}_ephemeral_read_only",
                    "case_sensitive": snapshot.get("case_sensitive", True),
                    "preexisting_dirty_files": [],
                    "preexisting_ignored_files": [],
                }
            )
        else:
            unavailable = _scope_unverified_result(
                "ephemeral_scope_baseline_unavailable",
                snapshot,
            )
            unavailable["scope_session_lifecycle"] = "ephemeral-unverified"
            return unavailable
    pre_audit: dict[str, Any] | None = None
    if session_id:
        pre_audit = audit_scope("pre_verification")
        if pre_audit.get("status") != "in_scope":
            return _scope_blocked_result(
                str(pre_audit.get("reason") or "scope_audit_failed"),
                pre_audit,
            )
        _apply_audit_to_payload(payload, pre_audit)
        if payload["actual_changed_files"] and not payload["task_diff_sha256"]:
            return _scope_blocked_result(
                "task_diff_fingerprint_required",
                pre_audit,
            )
    execution_specs = [
        {
            **spec,
            "argv": _validate_verification_argv(
                spec["argv"], cwd, repository_root
            ),
        }
        for spec in specs
    ]
    payload["verification_command_specs"] = [
        trusted_command_runner.command_spec_material(
            command_id=spec["id"],
            command=spec["argv"],
            cwd=cwd,
            evidence_id=spec["evidence_id"],
            oracle=spec["oracle"],
            timeout_seconds=spec["timeout_seconds"],
        )
        for spec in execution_specs
    ]

    def execute_verification_pass(context_sha256: str) -> None:
        command_results: list[dict[str, Any]] = []
        evidence_items: list[dict[str, Any]] = []
        for spec in execution_specs:
            run = gate.trusted_runner.run_trusted_command(
                verification_context_sha256_value=context_sha256,
                command_id=spec["id"],
                command=spec["argv"],
                cwd=cwd,
                evidence_root=evidence_root,
                evidence_id=spec["evidence_id"],
                oracle=spec["oracle"],
                timeout_seconds=spec["timeout_seconds"],
            )
            command_results.append(dict(run.command_result))
            evidence_items.append(dict(run.evidence))
        # Only the most recent pass is completion evidence.  Prior-pass logs may
        # remain as artifacts, but cannot be mistaken for the final stable run.
        payload["command_results"] = command_results
        payload["evidence"] = evidence_items

    all_command_ids = [spec["id"] for spec in execution_specs]
    all_evidence_ids = [spec["evidence_id"] for spec in execution_specs]
    for criterion in payload["acceptance_criteria"]:
        if not criterion.get("command_ids"):
            criterion["command_ids"] = list(all_command_ids)
        if not criterion.get("evidence_ids"):
            criterion["evidence_ids"] = list(all_evidence_ids)
    payload["acceptance_mapping_source"] = "post_execution_generated"
    # Finalize the deterministic acceptance mapping before command execution so
    # command evidence and the eventual Gate result share one context digest.
    execute_verification_pass(_verification_context_sha256(payload))
    if ephemeral_baseline is not None:
        post_ephemeral = gate.scope_guard.git_scope.capture_git_snapshot(
            repository_root,
            workspace_mode=str(ephemeral_baseline.get("workspace_mode") or "git"),
        )
        if post_ephemeral.get("scope_baseline_status") != "available":
            unverified = _scope_unverified_result(
                "ephemeral_scope_post_verification_unavailable",
                post_ephemeral,
            )
            unverified["command_results"] = list(payload["command_results"])
            unverified["scope_session_lifecycle"] = "ephemeral-unverified"
            return unverified
        ephemeral_changed = _ephemeral_snapshot_changed(
            ephemeral_baseline,
            post_ephemeral,
        )
        if ephemeral_changed:
            blocked = _scope_blocked_result(
                "verification_changed_workspace_without_scope_session",
                post_ephemeral,
            )
            blocked["command_results"] = list(payload["command_results"])
            blocked["scope_session_lifecycle"] = "ephemeral-write-blocked"
            return blocked
    verification_scope_unstable = False
    if session_id:
        post_audit = audit_scope("post_verification")
        pre_files = list((pre_audit or {}).get("actual_changed_files") or [])
        post_files = list(post_audit.get("actual_changed_files") or [])
        pre_task_diff_sha256 = _task_diff_sha256(pre_audit)
        post_task_diff_sha256 = _task_diff_sha256(post_audit)
        if post_audit.get("status") != "in_scope":
            posthoc_map = _posthoc_verification_scope_map(
                contract,
                pre_audit,
                post_audit,
                list(payload["change_scope_map"]),
            )
            if posthoc_map is not None:
                payload["change_scope_map"] = posthoc_map
                post_audit = reclassify_scope(
                    post_audit,
                    "post_verification_reclassified",
                )
                post_files = list(post_audit.get("actual_changed_files") or [])
                post_task_diff_sha256 = _task_diff_sha256(post_audit)
            if post_audit.get("status") != "in_scope":
                return _scope_blocked_result(
                    str(post_audit.get("reason") or "scope_audit_failed"),
                    post_audit,
                )
        if _verification_scope_changed(pre_audit, post_audit):
            classification = _verification_change_classification(pre_audit, post_audit)
            if classification["status"] == "blocked":
                blocked_audit = dict(post_audit)
                blocked_audit["verification_change_classification"] = classification
                return _scope_blocked_result(
                    "verification_produced_true_scope_violation",
                    blocked_audit,
                )
            _apply_audit_to_payload(payload, post_audit)
            # Verification may legitimately update snapshots, generated files,
            # formatter output, or source support.  Re-run once against the new
            # authoritative diff and require the second pass to be stable.
            execute_verification_pass(_verification_context_sha256(payload))
            stable_audit = audit_scope("post_verification_stability_rerun")
            if stable_audit.get("status") != "in_scope":
                stable_posthoc_map = _posthoc_verification_scope_map(
                    contract,
                    post_audit,
                    stable_audit,
                    list(payload["change_scope_map"]),
                )
                if stable_posthoc_map is not None:
                    payload["change_scope_map"] = stable_posthoc_map
                    stable_audit = reclassify_scope(
                        stable_audit,
                        "post_verification_stability_reclassified",
                    )
                if stable_audit.get("status") != "in_scope":
                    return _scope_blocked_result(
                        str(stable_audit.get("reason") or "scope_audit_failed"),
                        stable_audit,
                    )
            stable_classification = _verification_change_classification(
                post_audit, stable_audit
            )
            if stable_classification["status"] == "blocked":
                blocked_audit = dict(stable_audit)
                blocked_audit["verification_change_classification"] = (
                    stable_classification
                )
                return _scope_blocked_result(
                    "verification_produced_true_scope_violation",
                    blocked_audit,
                )
            verification_scope_unstable = _verification_scope_changed(
                post_audit, stable_audit
            )
            _apply_audit_to_payload(payload, stable_audit)
            payload["verification_scope_reconciliation"] = {
                "status": "unstable" if verification_scope_unstable else "reconciled",
                "pre_verification_actual_changed_files": pre_files,
                "first_pass_actual_changed_files": post_files,
                "final_actual_changed_files": list(
                    stable_audit.get("actual_changed_files") or []
                ),
                "pre_verification_task_diff_sha256": pre_task_diff_sha256,
                "first_pass_task_diff_sha256": post_task_diff_sha256,
                "final_task_diff_sha256": _task_diff_sha256(stable_audit),
                "first_pass_classification": classification,
                "stability_rerun_classification": stable_classification,
                "verification_passes": 2,
                "warning": (
                    "verification output did not stabilize after the bounded rerun"
                    if verification_scope_unstable
                    else "verification changed the diff; the stable rerun and final Git state are authoritative"
                ),
            }
    trusted_gate_result_receipt = None
    if session_id and not verification_scope_unstable:
        result, trusted_gate_result_receipt = (
            gate._evaluate_verification_gate_for_scope_completion(
                payload,
                trusted_review_receipt_resolver=trusted_review_receipt_resolver,
                trusted_task_identity_ref=trusted_task_identity_ref,
                trusted_implementer_identity_ref=trusted_implementer_identity_ref,
            )
        )
    else:
        result = gate.evaluate_verification_gate(
            payload,
            execution_trusted=True,
            trusted_review_receipt_resolver=trusted_review_receipt_resolver,
            trusted_task_identity_ref=trusted_task_identity_ref,
            trusted_implementer_identity_ref=trusted_implementer_identity_ref,
        )
    if verification_scope_unstable:
        result["completion_decision"] = "unverified"
        result["verification_status"] = "unverified"
        result["reason"] = "verification_scope_did_not_stabilize_after_rerun"
    if payload.get("verification_scope_reconciliation"):
        result["verification_scope_reconciliation"] = dict(
            payload["verification_scope_reconciliation"]
        )
    if session_id:
        result["scope_session_lifecycle"] = "active"
        if result.get("completion_decision") == "pass":
            try:
                completion_receipt = (
                    gate.scope_guard._issue_trusted_scope_preclose_receipt(
                        trusted_gate_result_receipt,
                        payload["final_scope_audit"],
                        completion_result=str(payload.get("primary_goal") or "verified"),
                    )
                )
                final_scope_completion_audit = gate.scope_guard.audit_diff(
                    session_id,
                    claimed_changed_files=list(payload["claimed_changed_files"]),
                    change_scope_map=list(payload["change_scope_map"]),
                    verification_status="pass",
                    completion_result=str(payload.get("primary_goal") or "verified"),
                    scope_contract_sha256=str(
                        payload.get("scope_contract_sha256") or ""
                    ),
                    phase="final",
                    expected_repository_root=repository_root,
                    expected_primary_goal=str(payload.get("primary_goal") or ""),
                    expected_acceptance_criteria=list(
                        payload["acceptance_criteria"]
                    ),
                    require_verification_binding=True,
                    trusted_completion_receipt=completion_receipt,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                result["completion_decision"] = "unverified"
                result["verification_status"] = "unverified"
                result["reason"] = "scope_finalization_failed"
                result["scope_finalization_error"] = str(exc)
            else:
                result["final_scope_completion_audit"] = (
                    final_scope_completion_audit
                )
                completion_record = final_scope_completion_audit.get(
                    "verified_completion_record"
                )
                completion_record_problems = (
                    gate.scope_guard._verified_completion_record_problems(
                        completion_record,
                        completion_receipt,
                    )
                )
                if (
                    final_scope_completion_audit.get("status") == "in_scope"
                    and final_scope_completion_audit.get("session_closed") is True
                    and not completion_record_problems
                ):
                    result["scope_session_lifecycle"] = "closed"
                    completion_warnings = list(
                        final_scope_completion_audit.get("completion_warnings") or []
                    )
                    if completion_warnings:
                        result["diagnostic_warnings"] = [
                            *list(result.get("diagnostic_warnings") or []),
                            *completion_warnings,
                        ]
                else:
                    result["completion_decision"] = "unverified"
                    result["verification_status"] = "unverified"
                    result["reason"] = str(
                        final_scope_completion_audit.get("reason")
                        or "scope_finalization_incomplete"
                    )
                    if completion_record_problems:
                        result["scope_finalization_error"] = completion_record_problems[0]
    else:
        result["scope_session_lifecycle"] = "ephemeral-read-only"
    result["status"] = result["completion_decision"].upper()
    if payload.get("task_diff_sha256"):
        result["task_diff_sha256"] = payload["task_diff_sha256"]
    return result

def run_and_evaluate(
    contract_path: Path,
    repository_root: Path,
    cwd: Path,
    evidence_root: Path | None = None,
    artifact_root: Path | None = None,
    *,
    trusted_review_receipt_resolver: Callable[[str], Any] | None = None,
    trusted_task_identity_ref: str = "",
    trusted_implementer_identity_ref: str = "",
) -> dict[str, Any]:
    """Run all planned argv and evaluate digest-bound command evidence."""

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
            trusted_review_receipt_resolver=trusted_review_receipt_resolver,
            trusted_task_identity_ref=trusted_task_identity_ref,
            trusted_implementer_identity_ref=trusted_implementer_identity_ref,
        )
        result["evidence_lifecycle"] = "retained"
        return result
    with tempfile.TemporaryDirectory(prefix="wuyong-verification-") as temporary:
        result = _execute(
            contract,
            resolved_repository_root,
            resolved_cwd,
            Path(temporary),
            trusted_review_receipt_resolver=trusted_review_receipt_resolver,
            trusted_task_identity_ref=trusted_task_identity_ref,
            trusted_implementer_identity_ref=trusted_implementer_identity_ref,
        )
    _mark_temporary_evidence_cleaned(result)
    return result
