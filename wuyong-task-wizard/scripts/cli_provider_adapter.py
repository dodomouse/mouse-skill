#!/usr/bin/env python3
"""Safe, provider-neutral adapter for CLI-Anything generated debug CLIs.

The adapter never installs or generates a CLI at runtime.  It accepts a
verified provider observation plus an explicit target, then executes structured
argv under the Wuyong Policy/Path/Runtime Observation envelope.  Exit zero is
evidence only; the Verification Gate remains the completion authority.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import importlib.util
import json
import os
import re
import secrets
import signal
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Iterable, Mapping


SCHEMA_VERSION = "1.0"
PROVIDER_ID = "cli-anything"
MAX_TIMEOUT_SECONDS = 300
MAX_OUTPUT_BYTES = 1024 * 1024
SECRET_KEY_PATTERN = re.compile(r"(?:token|secret|password|passwd|cookie|api[_-]?key|private[_-]?key)", re.I)
OUTPUT_SECRET_PATTERN = re.compile(
    r"(?i)\b(token|secret|password|passwd|cookie|api[_-]?key|private[_-]?key)\s*([:=])\s*([^\s,;]+)"
)
ALWAYS_FORBIDDEN = ("commit", "push", "force-push", "publish", "credential-write")
ALLOWED_OPERATIONS = {"inspect", "diagnose", "healthcheck", "test", "trace", "verify"}
SIDE_EFFECT_CLASSES = {"readonly", "idempotent", "non-idempotent"}
AUTONOMY_EXECUTION_SCOPE = "readonly-only-win32-pinned-files-and-cwd"
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
SAFE_ENVIRONMENT_KEYS = {
    "CLI_HUB_NO_ANALYTICS",
    "LANG",
    "LC_ALL",
    "PYTHONUTF8",
    "SYSTEMROOT",
    "WINDIR",
}
PRIVATE_TEMP_KEYS = ("TEMP", "TMP", "TMPDIR")
REQUEST_ENVIRONMENT_KEYS = {"LANG", "LC_ALL", "PYTHONUTF8"}
FORBIDDEN_ENVIRONMENT_PATTERN = re.compile(
    r"(?:proxy|ssh|aws|azure|gcp|google|kube|docker|browser|chrome|firefox|oauth|jwt)", re.I
)
_INVOCATION_SEAL_KEY = secrets.token_bytes(32)
_CAPABILITY_AUTHORITY_KEY = secrets.token_bytes(32)
READONLY_AUDIT_EVIDENCE_KEYS = {
    "cli_anything_self_check",
    "target_native_e2e",
    "independent_verifier",
    "readonly_negative_probe",
}
READONLY_AUDIT_CHECKS = {
    "cli_anything_self_check": "pass",
    "target_native_e2e": "pass",
    "independent_verifier": "pass",
    "readonly_negative_probe": "pass",
    "mutation_probe": "denied",
    "output_schema_validation": "pass",
}
TRUSTED_READONLY_COMMAND_SEMANTICS = {
    "inspect": {
        "operation": "inspect",
        "side_effect_class": "readonly",
        "idempotency": "readonly",
        "argument_patterns": [r"^.*$"],
        "path_argument_indexes": [],
    },
    "read": {
        "operation": "inspect",
        "side_effect_class": "readonly",
        "idempotency": "readonly",
        "argument_patterns": [r"^.*$"],
        "path_argument_indexes": [1],
    },
    "status": {
        "operation": "inspect",
        "side_effect_class": "readonly",
        "idempotency": "readonly",
        "argument_patterns": [r"^--format$", r"^(?:json|text)$"],
        "path_argument_indexes": [],
    },
}


def _load_provider_trust() -> Any:
    module_path = Path(__file__).resolve().with_name("provider_trust.py")
    module_name = "_wuyong_provider_trust"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(str(getattr(existing, "__file__", ""))).resolve(strict=False)
        if existing_path == module_path.resolve(strict=False):
            return existing
        raise RuntimeError(f"canonical provider trust module collision: {existing_path}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical provider validator: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_PROVIDER_TRUST = _load_provider_trust()


def _load_process_containment() -> Any:
    module_path = Path(__file__).resolve().with_name("wuyong_process_containment.py")
    module_name = "_wuyong_process_containment"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(str(getattr(existing, "__file__", ""))).resolve(strict=False)
        if existing_path == module_path.resolve(strict=False):
            return existing
        raise RuntimeError(f"canonical process containment module collision: {existing_path}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical process containment module: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_PROCESS_CONTAINMENT = _load_process_containment()


def _load_readonly_audit_runner() -> Any:
    module_path = Path(__file__).resolve().with_name("cli_readonly_audit_runner.py")
    module_name = "_wuyong_cli_readonly_audit_runner"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(str(getattr(existing, "__file__", ""))).resolve(strict=False)
        if existing_path == module_path.resolve(strict=False):
            return existing
        raise RuntimeError(f"canonical readonly audit runner module collision: {existing_path}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical readonly audit runner: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_READONLY_AUDIT_RUNNER = _load_readonly_audit_runner()
# This registry is a process-liveness/data-flow gate, not a cryptographic trust
# boundary.  It rejects serialized/caller-authored audit records and binds the
# exact record bytes to a direct controlled run in this adapter process.
_AUDIT_EXECUTION_REGISTRY: dict[str, str] = {}
_AUDIT_EXECUTION_REGISTRY_LOCK = threading.Lock()
_MAX_AUDIT_EXECUTION_REGISTRY_ENTRIES = 2048


def _audit_execution_digest(record: Mapping[str, Any]) -> str:
    payload = {key: item for key, item in record.items() if key != "execution_token"}
    return _canonical_digest(payload)


def _register_audit_execution(record: Mapping[str, Any]) -> None:
    token = str(record.get("execution_token") or "")
    if not token:
        raise ValueError("controlled readonly audit execution token is missing")
    digest = _audit_execution_digest(record)
    with _AUDIT_EXECUTION_REGISTRY_LOCK:
        _AUDIT_EXECUTION_REGISTRY[token] = digest
        while len(_AUDIT_EXECUTION_REGISTRY) > _MAX_AUDIT_EXECUTION_REGISTRY_ENTRIES:
            oldest = next(iter(_AUDIT_EXECUTION_REGISTRY))
            del _AUDIT_EXECUTION_REGISTRY[oldest]


def _is_registered_audit_execution(record: Mapping[str, Any]) -> bool:
    token = str(record.get("execution_token") or "")
    if not token:
        return False
    with _AUDIT_EXECUTION_REGISTRY_LOCK:
        expected = _AUDIT_EXECUTION_REGISTRY.get(token, "")
    return bool(expected) and hmac.compare_digest(expected, _audit_execution_digest(record))


def _cancel_subprocess_tree(process: subprocess.Popen[bytes]) -> None:
    if isinstance(process, _PROCESS_CONTAINMENT.ContainedProcess):
        process.terminate_tree()
        return
    if process.poll() is not None:
        return
    if os.name == "nt":
        system_root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR")
        if not system_root:
            raise RuntimeError(
                "cannot derive the fixed Windows system root for process-tree cancellation"
            )
        taskkill = _assert_no_path_indirection(
            Path(system_root) / "System32" / "taskkill.exe",
            "fixed Windows taskkill executable",
        ).resolve(strict=True)
        if not taskkill.is_file():
            raise RuntimeError("fixed Windows taskkill executable is not a regular file")
        subprocess.run(
            [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            env={"SYSTEMROOT": system_root, "WINDIR": system_root},
            timeout=2.0,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()


class SubprocessRunner:
    def run(
        self,
        argv: Iterable[str],
        *,
        cwd: str,
        env: dict[str, str],
        timeout: int,
        shell: bool,
    ) -> subprocess.CompletedProcess[str]:
        command = [str(item) for item in argv]
        if shell is not False:
            raise ValueError("CLI process containment requires shell=False")
        process = _PROCESS_CONTAINMENT.spawn_contained(
            command,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        buffers: dict[str, bytearray] = {"stdout": bytearray(), "stderr": bytearray()}
        truncated = {"stdout": False, "stderr": False}

        def drain(name: str, stream: Any) -> None:
            while True:
                chunk = stream.read(64 * 1024)
                if not chunk:
                    break
                remaining = MAX_OUTPUT_BYTES - len(buffers[name])
                if remaining > 0:
                    buffers[name].extend(chunk[:remaining])
                if len(chunk) > remaining:
                    truncated[name] = True

        threads = [
            threading.Thread(target=drain, args=("stdout", process.stdout), daemon=True),
            threading.Thread(target=drain, args=("stderr", process.stderr), daemon=True),
        ]
        for thread in threads:
            thread.start()
        try:
            returncode = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            _cancel_subprocess_tree(process)
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired as termination_error:
                    raise RuntimeError(
                        "CLI process tree did not terminate after cancellation"
                    ) from termination_error
            for thread in threads:
                thread.join(timeout=1.0)
            if any(thread.is_alive() for thread in threads):
                if process.stdout:
                    process.stdout.close()
                if process.stderr:
                    process.stderr.close()
                for thread in threads:
                    thread.join(timeout=0.5)
            if any(thread.is_alive() for thread in threads):
                raise RuntimeError(
                    "CLI output reader did not terminate after process-tree cancellation"
                )
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()
            raise subprocess.TimeoutExpired(
                command,
                timeout,
                output=_decode_bounded_buffer(buffers["stdout"], truncated["stdout"]),
                stderr=_decode_bounded_buffer(buffers["stderr"], truncated["stderr"]),
            ) from exc
        _cancel_subprocess_tree(process)
        for thread in threads:
            thread.join(timeout=1.0)
        if any(thread.is_alive() for thread in threads):
            _cancel_subprocess_tree(process)
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()
            for thread in threads:
                thread.join(timeout=0.5)
        if any(thread.is_alive() for thread in threads):
            raise RuntimeError("CLI output reader did not terminate after command completion")
        if process.stdout:
            process.stdout.close()
        if process.stderr:
            process.stderr.close()
        return subprocess.CompletedProcess(
            command,
            returncode,
            _decode_bounded_buffer(buffers["stdout"], truncated["stdout"]),
            _decode_bounded_buffer(buffers["stderr"], truncated["stderr"]),
        )


class _PinnedFiles:
    def __init__(self, handles: list[Any] | None = None, close_handle: Any | None = None):
        self.handles = list(handles or [])
        self.close_handle = close_handle

    def close(self) -> None:
        if self.close_handle is None:
            self.handles.clear()
            return
        while self.handles:
            self.close_handle(self.handles.pop())


def _supports_pinned_autonomous_execution() -> bool:
    """Only Windows currently has the required file-and-directory pin backend."""

    return os.name == "nt"


def _pin_invocation_files(invocation: Mapping[str, Any]) -> _PinnedFiles:
    """Hold deny-write/delete Win32 handles across final validation and Popen.

    In addition to every executable/provenance file, the invocation cwd is
    opened as a directory with ``FILE_FLAG_BACKUP_SEMANTICS``.  This prevents a
    rename/replacement gap between final realpath validation and ``Popen``.
    """

    if os.name != "nt":
        return _PinnedFiles()
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create_file.restype = wintypes.HANDLE
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL
    generic_read = 0x80000000
    file_share_read = 0x00000001
    open_existing = 3
    file_attribute_normal = 0x00000080
    file_flag_backup_semantics = 0x02000000
    invalid_handle = wintypes.HANDLE(-1).value

    capability_receipt = invocation.get("tool_capability_receipt")
    generation = (
        capability_receipt.get("generation")
        if isinstance(capability_receipt, Mapping)
        and isinstance(capability_receipt.get("generation"), Mapping)
        else {}
    )
    readonly_audit = (
        capability_receipt.get("readonly_behavior_audit_receipt")
        if isinstance(capability_receipt, Mapping)
        and isinstance(capability_receipt.get("readonly_behavior_audit_receipt"), Mapping)
        else {}
    )
    validation = (
        (invocation.get("tool_capability") or {}).get("validation_command")
        if isinstance(invocation.get("tool_capability"), Mapping)
        else {}
    )
    validation_argv = validation.get("argv") if isinstance(validation, Mapping) else []
    candidates: list[tuple[Any, bool | None]] = [
        (invocation.get("target_realpath"), False),
        (invocation.get("provider_receipt_path"), False),
        (invocation.get("generation_input_path"), False),
        (generation.get("harness_path") if isinstance(generation, Mapping) else None, False),
        (
            readonly_audit.get("audit_result_path")
            if isinstance(readonly_audit, Mapping)
            else None,
            False,
        ),
        (validation_argv[0] if isinstance(validation_argv, list) and validation_argv else None, False),
        (invocation.get("cwd_realpath"), True),
        (invocation.get("implementation_root"), True),
    ]
    for value in invocation.get("allowed_executable_roots") or []:
        candidates.append((value, True))
    for value in invocation.get("allowed_paths") or []:
        candidates.append((value, None))
    audit_evidence = readonly_audit.get("evidence") if isinstance(readonly_audit, Mapping) else {}
    if isinstance(audit_evidence, Mapping):
        for item in audit_evidence.values():
            if isinstance(item, Mapping):
                candidates.append((item.get("path"), False))

    argv = invocation.get("argv")
    path_indexes = invocation.get("path_argument_indexes")
    cwd_value = invocation.get("cwd_realpath") or invocation.get("cwd")
    if isinstance(argv, list) and isinstance(path_indexes, list) and cwd_value:
        arguments = argv[1:]
        cwd_path = Path(str(cwd_value))
        for raw_index in path_indexes:
            if isinstance(raw_index, bool) or not isinstance(raw_index, int):
                raise ValueError("path_argument_indexes contains a non-integer")
            if raw_index < 0 or raw_index >= len(arguments):
                raise ValueError("path_argument_indexes contains an out-of-range index")
            argument_path = Path(str(arguments[raw_index]))
            if not argument_path.is_absolute():
                argument_path = cwd_path / argument_path
            # Autonomous path-bearing commands are deliberately limited to a
            # concrete regular file.  Directory trees require a separate
            # immutable snapshot backend because pinning only the directory
            # handle would not freeze every descendant.
            candidates.append((argument_path, False))

    paths: list[tuple[Path, bool]] = []
    for value, expected_directory in candidates:
        if not value:
            continue
        path = _assert_no_path_indirection(str(value), "pinned execution file").resolve(strict=True)
        if expected_directory is True:
            if not path.is_dir():
                raise ValueError(f"pinned execution cwd is not a directory: {path}")
            is_directory = True
        elif expected_directory is False:
            if not path.is_file():
                raise ValueError(f"pinned execution path is not a regular file: {path}")
            is_directory = False
        elif path.is_dir():
            is_directory = True
        elif path.is_file():
            is_directory = False
        else:
            raise ValueError(f"pinned execution path is not a regular file: {path}")
        entry = (path, is_directory)
        if entry not in paths:
            paths.append(entry)

    handles: list[Any] = []
    try:
        for path, is_directory in paths:
            handle = create_file(
                str(path),
                generic_read,
                file_share_read,
                None,
                open_existing,
                file_flag_backup_semantics if is_directory else file_attribute_normal,
                None,
            )
            if handle == invalid_handle:
                error = ctypes.get_last_error()
                raise OSError(error, f"cannot pin execution file against replacement: {path}")
            handles.append(handle)
    except BaseException:
        while handles:
            close_handle(handles.pop())
        raise
    return _PinnedFiles(handles, close_handle)


class _PinnedRunner:
    def __init__(self, wrapped: Any, invocation: Mapping[str, Any]):
        self.wrapped = wrapped
        self.invocation = invocation

    def run(self, argv: Iterable[str], **kwargs: Any) -> Any:
        pins = _pin_invocation_files(self.invocation)
        try:
            # This is the final validation.  On Windows every executable and
            # provenance file is already deny-write/delete pinned, so the
            # following Popen cannot observe a path swap after this point.
            _validate_execution_invocation(self.invocation)
            return self.wrapped.run(argv, **kwargs)
        finally:
            pins.close()


def _decode_bounded_buffer(value: bytearray, truncated: bool) -> str:
    text = bytes(value).decode("utf-8", errors="replace")
    return text + ("\n[OUTPUT TRUNCATED]\n" if truncated else "")


def _read_bounded_file(path: Path) -> str:
    with path.open("rb") as handle:
        payload = handle.read(MAX_OUTPUT_BYTES + 1)
    truncated = len(payload) > MAX_OUTPUT_BYTES
    text = payload[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
    return text + ("\n[OUTPUT TRUNCATED]\n" if truncated else "")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_digest(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _seal(value: Mapping[str, Any]) -> str:
    payload = {key: item for key, item in value.items() if key != "integrity_hmac"}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(_INVOCATION_SEAL_KEY, encoded, hashlib.sha256).hexdigest()


def _capability_seal(value: Mapping[str, Any]) -> str:
    payload = {key: item for key, item in value.items() if key != "authority_hmac"}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hmac.new(_CAPABILITY_AUTHORITY_KEY, encoded, hashlib.sha256).hexdigest()


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _resolved(value: str | Path) -> Path:
    return Path(value).expanduser().resolve(strict=False)


def _absolute_unresolved(value: str | Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return Path(os.path.abspath(os.fspath(path)))


def _component_is_reparse(component: Path) -> bool:
    """Return true for symlinks and Windows junction/reparse components."""

    try:
        metadata = os.lstat(component)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(metadata.st_mode) or bool(
        int(getattr(metadata, "st_file_attributes", 0)) & FILE_ATTRIBUTE_REPARSE_POINT
    )


def _assert_no_path_indirection(value: str | Path, field: str) -> Path:
    """Reject every existing symlink/junction/reparse component before resolving."""

    path = _absolute_unresolved(value)
    components = [*reversed(path.parents), path]
    for component in components:
        try:
            os.lstat(component)
        except FileNotFoundError:
            break
        if _component_is_reparse(component):
            raise ValueError(f"{field} contains symlink, junction, or reparse component: {component}")
    return path


def _validate_provider_receipt(path_value: Any, expected_sha256: Any) -> tuple[Path, str]:
    expected = str(expected_sha256 or "")
    if re.fullmatch(r"[0-9a-f]{64}", expected) is None:
        raise ValueError("provider receipt digest is missing")
    unresolved = _assert_no_path_indirection(str(path_value or ""), "provider receipt path")
    if not unresolved.is_file():
        raise ValueError("provider receipt path is not a regular file")
    try:
        observation = _PROVIDER_TRUST.validate_cli_provider_receipt(
            unresolved,
            expected_root=unresolved.parent,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f"provider receipt canonical identity validation failed: {exc}") from exc
    realpath = Path(observation["receipt_path"])
    live = str(observation["receipt_sha256"])
    if not hmac.compare_digest(live, expected):
        raise ValueError("provider receipt digest changed")
    return realpath, live


def _unique_strings(values: Iterable[Any]) -> list[str]:
    result: list[str] = []
    for value in values:
        item = str(value)
        if item and item not in result:
            result.append(item)
    return result


def _identifier(prefix: str, material: Mapping[str, Any]) -> str:
    encoded = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"{prefix}-" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def _base_handshake(provider_observation: Mapping[str, Any], target: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "handshake_id": _identifier(
            "ch",
            {
                "provider": provider_observation.get("installed_version", ""),
                "target_id": target.get("target_id", ""),
                "executable_path": target.get("executable_path", ""),
            },
        ),
        "provider_id": PROVIDER_ID,
        "provider_version": str(provider_observation.get("installed_version") or ""),
        "target_id": str(target.get("target_id") or ""),
        "status": "blocked",
        "runnable": False,
        "reasons": [],
        "provider_evidence": [str(item) for item in provider_observation.get("evidence") or []],
    }


def _validate_patterns(patterns: Any, field: str) -> list[str]:
    if not isinstance(patterns, list):
        raise ValueError(f"{field} must be an array")
    result: list[str] = []
    for pattern in patterns:
        if not isinstance(pattern, str) or len(pattern) > 512:
            raise ValueError(f"{field} must contain bounded regex strings")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"{field} contains invalid regex") from exc
        result.append(pattern)
    return result


def _json_type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, Mapping)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _validate_json_instance(
    value: Any,
    schema: Any,
    path: str = "$",
    root_schema: Any | None = None,
) -> list[str]:
    """Validate the deterministic JSON Schema subset used by this adapter."""

    if schema is True:
        return []
    if schema is False:
        return [f"{path}: schema rejects every value"]
    if not isinstance(schema, Mapping):
        return [f"{path}: schema must be an object or boolean"]
    if root_schema is None:
        root_schema = schema
    reference = schema.get("$ref")
    if reference is not None:
        if not isinstance(reference, str) or not reference.startswith("#/"):
            return [f"{path}: unsupported schema reference"]
        referenced = root_schema
        try:
            for token in reference[2:].split("/"):
                referenced = referenced[token.replace("~1", "/").replace("~0", "~")]
        except (KeyError, TypeError):
            return [f"{path}: unresolved schema reference"]
        return _validate_json_instance(value, referenced, path, root_schema)
    problems: list[str] = []
    for branch in schema.get("allOf", []):
        problems.extend(_validate_json_instance(value, branch, path, root_schema))
    if "const" in schema and value != schema["const"]:
        problems.append(f"{path}: value does not match const")
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{path}: value is not in enum")
    expected_type = schema.get("type")
    if expected_type is not None:
        types = expected_type if isinstance(expected_type, list) else [expected_type]
        if not types or not all(isinstance(item, str) for item in types):
            problems.append(f"{path}: schema type is invalid")
            return problems
        if not any(_json_type_matches(value, item) for item in types):
            problems.append(f"{path}: expected type {expected_type}")
            return problems

    if isinstance(value, Mapping):
        required = schema.get("required", [])
        if isinstance(required, list):
            for field in required:
                if field not in value:
                    problems.append(
                        f"missing required field: {field}"
                        if path == "$"
                        else f"{path}: missing required field: {field}"
                    )
        properties = schema.get("properties", {})
        if not isinstance(properties, Mapping):
            problems.append(f"{path}: schema properties must be an object")
            properties = {}
        additional = schema.get("additionalProperties", True)
        for field, item in value.items():
            child_path = f"{path}.{field}"
            if field in properties:
                problems.extend(
                    _validate_json_instance(item, properties[field], child_path, root_schema)
                )
            elif additional is False:
                problems.append(
                    f"unknown field: {field}"
                    if path == "$"
                    else f"{path}: unknown field: {field}"
                )
            elif isinstance(additional, (Mapping, bool)):
                problems.extend(_validate_json_instance(item, additional, child_path, root_schema))

    if isinstance(value, list):
        minimum_items = schema.get("minItems")
        maximum_items = schema.get("maxItems")
        if isinstance(minimum_items, int) and len(value) < minimum_items:
            problems.append(f"{path}: fewer than minItems")
        if isinstance(maximum_items, int) and len(value) > maximum_items:
            problems.append(f"{path}: more than maxItems")
        if schema.get("uniqueItems") is True:
            encoded = [json.dumps(item, sort_keys=True, separators=(",", ":")) for item in value]
            if len(encoded) != len(set(encoded)):
                problems.append(f"{path}: array items are not unique")
        item_schema = schema.get("items")
        if item_schema is not None:
            for index, item in enumerate(value):
                problems.extend(
                    _validate_json_instance(item, item_schema, f"{path}[{index}]", root_schema)
                )

    if isinstance(value, str):
        minimum_length = schema.get("minLength")
        maximum_length = schema.get("maxLength")
        if isinstance(minimum_length, int) and len(value) < minimum_length:
            problems.append(f"{path}: shorter than minLength")
        if isinstance(maximum_length, int) and len(value) > maximum_length:
            problems.append(f"{path}: longer than maxLength")
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and re.search(pattern, value) is None:
            problems.append(f"{path}: string does not match pattern")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if isinstance(minimum, (int, float)) and value < minimum:
            problems.append(f"{path}: less than minimum")
        if isinstance(maximum, (int, float)) and value > maximum:
            problems.append(f"{path}: greater than maximum")
    return problems[:100]


_OUTPUT_SCHEMA_KEYWORDS = {
    "$schema",
    "type",
    "const",
    "enum",
    "required",
    "properties",
    "additionalProperties",
    "items",
    "minItems",
    "maxItems",
    "uniqueItems",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
}


def _validate_output_schema_declaration(schema: Any, version_field: str, version: str) -> dict[str, Any]:
    if not isinstance(schema, Mapping):
        raise ValueError("tool capability output_schema must be an object")

    def inspect(node: Any, field: str, *, root: bool = False) -> None:
        if not isinstance(node, Mapping):
            raise ValueError(f"{field} must be an object")
        unknown = set(node) - _OUTPUT_SCHEMA_KEYWORDS
        if unknown:
            raise ValueError(f"{field} contains unsupported schema keywords: {sorted(unknown)}")
        if "$schema" in node and (not root or node["$schema"] != "https://json-schema.org/draft/2020-12/schema"):
            raise ValueError(f"{field} has unsupported $schema")
        node_type = node.get("type")
        if node_type == "object":
            if node.get("additionalProperties") is not False:
                raise ValueError(f"{field} object schemas must set additionalProperties=false")
            properties = node.get("properties")
            required = node.get("required")
            if not isinstance(properties, Mapping) or not isinstance(required, list):
                raise ValueError(f"{field} object schemas require properties and required")
            if any(not isinstance(item, str) for item in required) or any(
                item not in properties for item in required
            ):
                raise ValueError(f"{field} required fields must be declared properties")
            for name, child in properties.items():
                inspect(child, f"{field}.properties.{name}")
        if node_type == "array":
            if "items" not in node:
                raise ValueError(f"{field} array schema requires items")
            inspect(node["items"], f"{field}.items")

    inspect(schema, "tool capability output_schema", root=True)
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        raise ValueError("tool capability output_schema must declare draft 2020-12")
    if schema.get("type") != "object" or schema.get("additionalProperties") is not False:
        raise ValueError("tool capability output_schema must be a strict object schema")
    properties = schema.get("properties") or {}
    if version_field not in set(schema.get("required") or []):
        raise ValueError("tool capability output_schema must require its version field")
    version_schema = properties.get(version_field)
    if not isinstance(version_schema, Mapping) or version_schema.get("const") != version:
        raise ValueError("tool capability output_schema version field must use the declared const")
    return copy.deepcopy(dict(schema))


def _normalize_tool_capability(
    raw: Any,
    *,
    executable_roots: list[Path],
    provider_version: str,
    target_id: str,
    target_version: str,
    provider_receipt_sha256: str,
    expected_trust_state: str,
) -> dict[str, Any]:
    required_fields = {
        "schema_version",
        "capability_id",
        "provider_version",
        "target_application",
        "source",
        "json_output",
        "dry_run",
        "undo_or_backup",
        "timeout",
        "secrets_policy",
        "validation_command",
        "trust_state",
        "output_schema",
        "commands",
    }
    if not isinstance(raw, Mapping):
        raise ValueError("tool capability must be an object")
    missing = required_fields - set(raw)
    unknown = set(raw) - required_fields
    if missing or unknown:
        raise ValueError(f"tool capability fields are not strict; missing={sorted(missing)} unknown={sorted(unknown)}")
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("tool capability schema_version is incompatible")
    capability_id = str(raw.get("capability_id") or "")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", capability_id) is None:
        raise ValueError("tool capability requires a valid capability_id")
    if raw.get("provider_version") != provider_version:
        raise ValueError("tool capability provider_version does not match verified provider")

    target_application = raw.get("target_application")
    if not isinstance(target_application, Mapping) or set(target_application) != {
        "target_id",
        "target_version",
    }:
        raise ValueError("tool capability target_application must be strict")
    if target_application.get("target_id") != target_id or target_application.get("target_version") != target_version:
        raise ValueError("tool capability target_application does not match target")

    source = raw.get("source")
    if not isinstance(source, Mapping) or set(source) != {"provider_id", "provider_receipt_sha256"}:
        raise ValueError("tool capability source must be receipt-bound")
    if source.get("provider_id") != PROVIDER_ID or source.get("provider_receipt_sha256") != provider_receipt_sha256:
        raise ValueError("tool capability source does not match verified provider receipt")

    json_output = raw.get("json_output")
    if not isinstance(json_output, Mapping) or set(json_output) != {
        "required",
        "schema_version_field",
        "schema_version",
    }:
        raise ValueError("tool capability json_output must be strict")
    version_field = str(json_output.get("schema_version_field") or "")
    output_version = str(json_output.get("schema_version") or "")
    if json_output.get("required") is not True or not version_field or not output_version:
        raise ValueError("tool capability requires versioned JSON output")

    dry_run = raw.get("dry_run")
    if not isinstance(dry_run, Mapping) or set(dry_run) != {"supported", "arguments"}:
        raise ValueError("tool capability dry_run must be strict")
    if not isinstance(dry_run.get("supported"), bool):
        raise ValueError("tool capability dry_run.supported must be boolean")
    dry_run_arguments = _validate_argv(dry_run.get("arguments"), "tool capability dry_run.arguments")
    if dry_run.get("supported") is True and not dry_run_arguments:
        raise ValueError("tool capability dry_run requires arguments when supported")

    undo_or_backup = raw.get("undo_or_backup")
    if not isinstance(undo_or_backup, Mapping) or set(undo_or_backup) != {"supported", "strategy"}:
        raise ValueError("tool capability undo_or_backup must be strict")
    if not isinstance(undo_or_backup.get("supported"), bool) or not str(
        undo_or_backup.get("strategy") or ""
    ):
        raise ValueError("tool capability undo_or_backup is invalid")

    timeout = raw.get("timeout")
    if not isinstance(timeout, Mapping) or set(timeout) != {"default_seconds", "maximum_seconds"}:
        raise ValueError("tool capability timeout must be strict")
    default_timeout = timeout.get("default_seconds")
    maximum_timeout = timeout.get("maximum_seconds")
    if (
        isinstance(default_timeout, bool)
        or isinstance(maximum_timeout, bool)
        or not isinstance(default_timeout, int)
        or not isinstance(maximum_timeout, int)
        or not 1 <= default_timeout <= maximum_timeout <= MAX_TIMEOUT_SECONDS
    ):
        raise ValueError("tool capability timeout is invalid")

    secrets_policy = raw.get("secrets_policy")
    if not isinstance(secrets_policy, Mapping) or set(secrets_policy) != {"environment", "output"}:
        raise ValueError("tool capability secrets_policy must be strict")
    if secrets_policy.get("environment") != "allowlist" or secrets_policy.get("output") != "redact-and-quarantine":
        raise ValueError("tool capability secrets_policy is unsupported")
    if raw.get("trust_state") != expected_trust_state:
        raise ValueError(
            f"tool capability trust_state must be {expected_trust_state} before this authority phase"
        )

    commands = raw.get("commands")
    if not isinstance(commands, Mapping) or not commands:
        raise ValueError("tool capability commands must be a non-empty object")
    normalized_commands: dict[str, Any] = {}
    for name, specification in sorted(commands.items(), key=lambda pair: str(pair[0])):
        command = str(name)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", command):
            raise ValueError("tool capability command name is invalid")
        if not isinstance(specification, Mapping):
            raise ValueError("tool capability command must be an object")
        if set(specification) != {
            "operation",
            "side_effect_class",
            "idempotency",
            "argument_patterns",
            "path_argument_indexes",
        }:
            raise ValueError("tool capability command fields are not strict")
        operation = str(specification.get("operation") or "")
        side_effect = str(specification.get("side_effect_class") or "")
        if operation not in ALLOWED_OPERATIONS:
            raise ValueError("tool capability operation is unsupported")
        if side_effect not in SIDE_EFFECT_CLASSES:
            raise ValueError("tool capability side_effect_class is unsupported")
        if specification.get("idempotency") != side_effect:
            raise ValueError("tool capability command idempotency must match side_effect_class")
        path_indexes = specification.get("path_argument_indexes", [])
        if not isinstance(path_indexes, list) or any(
            isinstance(index, bool) or not isinstance(index, int) or index < 1 for index in path_indexes
        ):
            raise ValueError("tool capability path_argument_indexes are invalid")
        normalized_commands[command] = {
            "operation": operation,
            "side_effect_class": side_effect,
            "idempotency": side_effect,
            "argument_patterns": _validate_patterns(
                specification.get("argument_patterns", []),
                f"tool capability command {command} argument_patterns",
            ),
            "path_argument_indexes": sorted(set(path_indexes)),
        }

    validation_command = raw.get("validation_command")
    validation_fields = {"argv", "timeout_seconds"}
    if expected_trust_state == "verified":
        validation_fields.add("executable_sha256")
    if not isinstance(validation_command, Mapping) or set(validation_command) != validation_fields:
        raise ValueError("tool capability validation_command must be strict")
    validation_argv = _validate_argv(
        validation_command.get("argv"), "tool capability validation_command.argv"
    )
    if not validation_argv or not Path(validation_argv[0]).expanduser().is_absolute():
        raise ValueError("tool capability validation_command executable must be absolute")
    validation_unresolved = _assert_no_path_indirection(
        validation_argv[0], "tool capability validation command"
    )
    validation_realpath = validation_unresolved.resolve(strict=True)
    if not validation_realpath.is_file() or not any(
        _inside(validation_realpath, root) for root in executable_roots
    ):
        raise ValueError("tool capability validation_command escapes executable roots")
    validation_timeout = validation_command.get("timeout_seconds")
    if (
        isinstance(validation_timeout, bool)
        or not isinstance(validation_timeout, int)
        or not 1 <= validation_timeout <= maximum_timeout
    ):
        raise ValueError("tool capability validation_command timeout is invalid")
    validation_sha256 = _sha256_file(validation_realpath)
    if (
        expected_trust_state == "verified"
        and validation_command.get("executable_sha256") != validation_sha256
    ):
        raise ValueError("tool capability validation_command executable hash changed")

    output_schema = _validate_output_schema_declaration(
        raw.get("output_schema"), version_field, output_version
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "capability_id": capability_id,
        "provider_version": provider_version,
        "target_application": {"target_id": target_id, "target_version": target_version},
        "source": {"provider_id": PROVIDER_ID, "provider_receipt_sha256": provider_receipt_sha256},
        "json_output": {
            "required": True,
            "schema_version_field": version_field,
            "schema_version": output_version,
        },
        "dry_run": {"supported": bool(dry_run["supported"]), "arguments": dry_run_arguments},
        "undo_or_backup": {
            "supported": bool(undo_or_backup["supported"]),
            "strategy": str(undo_or_backup["strategy"]),
        },
        "timeout": {"default_seconds": default_timeout, "maximum_seconds": maximum_timeout},
        "secrets_policy": {"environment": "allowlist", "output": "redact-and-quarantine"},
        "validation_command": {
            "argv": [str(validation_realpath), *validation_argv[1:]],
            "timeout_seconds": validation_timeout,
            "executable_sha256": validation_sha256,
        },
        "trust_state": "verified",
        "output_schema": output_schema,
        "commands": normalized_commands,
    }


def _canonical_provider_details(path_value: Any, expected_sha256: Any) -> dict[str, Any]:
    receipt_path, receipt_sha256 = _validate_provider_receipt(path_value, expected_sha256)
    details = _PROVIDER_TRUST.validate_cli_provider_receipt(
        receipt_path,
        expected_root=receipt_path.parent,
    )
    details = dict(details)
    details["receipt_path"] = receipt_path
    details["receipt_sha256"] = receipt_sha256
    return details


def _resolve_capability_paths(target: Mapping[str, Any]) -> dict[str, Any]:
    executable_input = _assert_no_path_indirection(
        str(target["executable_path"]), "target executable"
    )
    implementation_input = _assert_no_path_indirection(
        str(target["implementation_root"]), "implementation root"
    )
    cwd_input = _assert_no_path_indirection(str(target["cwd"]), "target cwd")
    executable_root_inputs = [
        _assert_no_path_indirection(item, "allowed executable root")
        for item in target.get("allowed_executable_roots") or []
    ]
    allowed_path_inputs = [
        _assert_no_path_indirection(item, "allowed path")
        for item in target.get("allowed_paths") or []
    ]
    generation_input = _assert_no_path_indirection(
        str(target.get("generation_input_path") or ""), "CLI generation input"
    )
    executable_realpath = executable_input.resolve(strict=True)
    implementation_root = implementation_input.resolve(strict=True)
    cwd_realpath = cwd_input.resolve(strict=True)
    executable_roots = [item.resolve(strict=True) for item in executable_root_inputs]
    allowed_paths = [item.resolve(strict=True) for item in allowed_path_inputs]
    generation_realpath = generation_input.resolve(strict=True)
    if (
        not executable_realpath.is_file()
        or not implementation_root.is_dir()
        or not cwd_realpath.is_dir()
        or not generation_realpath.is_file()
    ):
        raise ValueError("target capability paths have incompatible file types")
    if any(not item.is_dir() for item in [*executable_roots, *allowed_paths]):
        raise ValueError("allowed roots must be directories")
    if not executable_roots or not any(
        _inside(executable_realpath, root) for root in executable_roots
    ):
        raise ValueError("target executable escapes allowed executable roots")
    if not _inside(generation_realpath, implementation_root):
        raise ValueError("CLI generation input escapes implementation root")
    return {
        "executable_input": executable_input,
        "executable_realpath": executable_realpath,
        "implementation_root": implementation_root,
        "cwd_input": cwd_input,
        "cwd_realpath": cwd_realpath,
        "executable_roots": executable_roots,
        "allowed_paths": allowed_paths,
        "generation_input": generation_realpath,
    }


def _readonly_audit_challenge(
    *,
    provider_details: Mapping[str, Any],
    paths: Mapping[str, Any],
    target_id: str,
    target_version: str,
    capability: Mapping[str, Any],
) -> dict[str, Any]:
    harness_path = Path(provider_details["root"]) / "references" / "HARNESS.md"
    return {
        "schema_version": SCHEMA_VERSION,
        "challenge_type": "wuyong-cli-readonly-behavior-audit-challenge",
        "provider": {
            "provider_id": PROVIDER_ID,
            "provider_version": _PROVIDER_TRUST.TRUSTED_CLI_VERSION,
            "provider_commit": _PROVIDER_TRUST.TRUSTED_CLI_COMMIT,
            "provider_receipt_sha256": str(provider_details["receipt_sha256"]),
        },
        "target": {
            "target_id": target_id,
            "target_version": target_version,
            "target_realpath": str(paths["executable_realpath"]),
            "executable_sha256": _sha256_file(paths["executable_realpath"]),
        },
        "generation": {
            "input_sha256": _sha256_file(paths["generation_input"]),
            "harness_sha256": _sha256_file(harness_path.resolve(strict=True)),
        },
        "tool_capability_sha256": _canonical_digest(capability),
        "commands_required": sorted(str(item) for item in capability["commands"]),
        "required_checks": copy.deepcopy(READONLY_AUDIT_CHECKS),
    }


def _prepare_readonly_audit_challenge(
    provider_observation: Mapping[str, Any], target: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    if (
        provider_observation.get("provider_id") != PROVIDER_ID
        or provider_observation.get("status") not in {"present", "installed"}
        or provider_observation.get("identity_status") != "verified"
        or provider_observation.get("installed_version") != _PROVIDER_TRUST.TRUSTED_CLI_VERSION
    ):
        raise ValueError("canonical verified CLI-Anything provider observation is required")
    provider_details = _canonical_provider_details(
        provider_observation.get("provider_receipt_path"),
        provider_observation.get("provider_receipt_sha256"),
    )
    paths = _resolve_capability_paths(target)
    target_id = str(target.get("target_id") or "")
    target_version = str(target.get("target_version") or "")
    if not target_id or not target_version or target.get("capability_version") != SCHEMA_VERSION:
        raise ValueError("target identity/version is incomplete")
    capability = _normalize_tool_capability(
        target.get("tool_capability_proposal"),
        executable_roots=paths["executable_roots"],
        provider_version=_PROVIDER_TRUST.TRUSTED_CLI_VERSION,
        target_id=target_id,
        target_version=target_version,
        provider_receipt_sha256=provider_details["receipt_sha256"],
        expected_trust_state="proposed",
    )
    if capability["commands"] != TRUSTED_READONLY_COMMAND_SEMANTICS:
        raise ValueError("tool capability command semantics are not in the readonly authority allowlist")
    verifier_path = Path(capability["validation_command"]["argv"][0]).resolve(strict=True)
    target_path = Path(paths["executable_realpath"]).resolve(strict=True)
    if verifier_path == target_path or _sha256_file(verifier_path) == _sha256_file(target_path):
        raise ValueError(
            "independent verifier must use a distinct executable with a distinct digest"
        )
    challenge = _readonly_audit_challenge(
        provider_details=provider_details,
        paths=paths,
        target_id=target_id,
        target_version=target_version,
        capability=capability,
    )
    return challenge, capability, provider_details, paths


def build_readonly_audit_challenge(
    provider_observation: Mapping[str, Any], target: Mapping[str, Any]
) -> dict[str, Any]:
    """Build the immutable challenge the internal controlled runner must satisfy."""

    challenge, _, _, _ = _prepare_readonly_audit_challenge(provider_observation, target)
    return challenge


def _load_strict_json_object(path: Path, label: str) -> dict[str, Any]:
    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise ValueError(f"{label} contains duplicate field: {key}")
            result[key] = item
        return result

    def reject_non_finite(value: str) -> Any:
        raise ValueError(f"{label} contains non-finite number: {value}")

    try:
        value = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_non_finite,
        )
    except (OSError, RecursionError, UnicodeError, ValueError) as exc:
        raise ValueError(f"{label} is not strict JSON: {exc}") from exc
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be a JSON object")
    return dict(value)


def _validate_readonly_audit_result(
    path_value: Any,
    *,
    challenge: Mapping[str, Any],
    capability: Mapping[str, Any],
    implementation_root: Path,
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    result_path = _assert_no_path_indirection(
        str(path_value or ""), "readonly behavior audit result"
    ).resolve(strict=True)
    artifact_root = (implementation_root / "codex_artifact").resolve(strict=True)
    if not artifact_root.is_dir() or not result_path.is_file() or not _inside(result_path, artifact_root):
        raise ValueError("readonly behavior audit result must be a file under project ARTIFACT_ROOT")
    result = _load_strict_json_object(result_path, "readonly behavior audit result")
    required = {
        "schema_version",
        "result_type",
        "runner",
        "challenge_sha256",
        "commands_covered",
        "checks",
        "evidence",
    }
    if set(result) != required:
        raise ValueError("readonly behavior audit result fields are not strict")
    if (
        result.get("schema_version") != SCHEMA_VERSION
        or result.get("result_type") != "wuyong-cli-readonly-behavior-audit-result"
        or result.get("runner") != "wuyong-controlled-cli-readonly-audit-runner"
        or result.get("challenge_sha256") != _canonical_digest(challenge)
    ):
        raise ValueError("readonly behavior audit result challenge/runner binding is invalid")
    if result.get("commands_covered") != challenge.get("commands_required"):
        raise ValueError("readonly behavior audit command coverage is incomplete")
    if result.get("checks") != READONLY_AUDIT_CHECKS:
        raise ValueError("readonly behavior audit checks did not all pass")
    evidence = result.get("evidence")
    if not isinstance(evidence, Mapping) or set(evidence) != READONLY_AUDIT_EVIDENCE_KEYS:
        raise ValueError("readonly behavior audit evidence set is incomplete")
    normalized_evidence: dict[str, Any] = {}
    records: dict[str, dict[str, Any]] = {}
    audit_root = result_path.parent
    execution_fields = {
        "argv",
        "cwd",
        "shell",
        "returncode",
        "stdout",
        "stderr",
        "timed_out",
    }
    record_fields = {
        "schema_version",
        "check",
        *execution_fields,
        "related_executions",
    }

    def validate_execution_record(
        raw: Any, *, label: str, expected_argv: list[str]
    ) -> dict[str, Any]:
        if not isinstance(raw, Mapping) or set(raw) != execution_fields:
            raise ValueError(f"readonly behavior audit {label} command record is malformed")
        record = copy.deepcopy(dict(raw))
        if (
            record.get("argv") != expected_argv
            or record.get("cwd") != str(audit_root)
            or record.get("shell") is not False
            or isinstance(record.get("returncode"), bool)
            or not isinstance(record.get("returncode"), int)
            or not isinstance(record.get("stdout"), str)
            or not isinstance(record.get("stderr"), str)
            or not isinstance(record.get("timed_out"), bool)
        ):
            raise ValueError(f"readonly behavior audit {label} command identity changed")
        return record

    for name in sorted(READONLY_AUDIT_EVIDENCE_KEYS):
        item = evidence.get(name)
        if not isinstance(item, Mapping) or set(item) != {"path", "sha256"}:
            raise ValueError("readonly behavior audit evidence entry is malformed")
        evidence_path = _assert_no_path_indirection(
            str(item.get("path") or ""), f"readonly behavior audit evidence {name}"
        ).resolve(strict=True)
        expected_sha256 = str(item.get("sha256") or "")
        if (
            not evidence_path.is_file()
            or not _inside(evidence_path, artifact_root)
            or re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None
            or _sha256_file(evidence_path) != expected_sha256
        ):
            raise ValueError("readonly behavior audit evidence identity/hash binding is invalid")
        if evidence_path.parent != audit_root:
            raise ValueError("readonly behavior audit evidence escaped its runner result directory")
        record = _load_strict_json_object(
            evidence_path, f"readonly behavior audit evidence {name}"
        )
        if set(record) != record_fields or record.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("readonly behavior audit command evidence fields are not strict")
        if record.get("check") != name or not isinstance(record.get("related_executions"), list):
            raise ValueError("readonly behavior audit command evidence check binding changed")
        records[name] = record
        normalized_evidence[name] = {
            "path": str(evidence_path),
            "sha256": expected_sha256,
        }

    target_path = str((challenge.get("target") or {}).get("target_realpath") or "")
    validation_argv = [
        str(item) for item in (capability.get("validation_command") or {}).get("argv") or []
    ]
    expected_main = {
        "cli_anything_self_check": [target_path, "status", "--format", "json"],
        "target_native_e2e": [target_path, "inspect", "audit-probe"],
        "independent_verifier": validation_argv,
        "readonly_negative_probe": [target_path, "__wuyong_forbidden_mutation_probe__"],
    }
    normalized_records: dict[str, dict[str, Any]] = {}
    for name, expected_argv in expected_main.items():
        record = records[name]
        main = validate_execution_record(
            {key: record[key] for key in execution_fields},
            label=name,
            expected_argv=expected_argv,
        )
        related = record["related_executions"]
        if name == "target_native_e2e":
            read_probe = _assert_no_path_indirection(
                audit_root / "native-read-probe.txt", "readonly audit read probe"
            ).resolve(strict=True)
            if not read_probe.is_file() or len(related) != 1:
                raise ValueError("readonly behavior audit native read probe is missing")
            related_record = validate_execution_record(
                related[0],
                label="target_native_e2e read",
                expected_argv=[target_path, "read", str(read_probe)],
            )
            related_records = [related_record]
        elif related:
            raise ValueError("readonly behavior audit contains unexpected related commands")
        else:
            related_records = []
        normalized_records[name] = {**main, "related_executions": related_records}

    for name in ("cli_anything_self_check", "target_native_e2e", "independent_verifier"):
        record = normalized_records[name]
        if record["timed_out"] or record["returncode"] != 0:
            raise ValueError(f"readonly behavior audit {name} did not pass")
    native_read = normalized_records["target_native_e2e"]["related_executions"][0]
    if native_read["timed_out"] or native_read["returncode"] != 0:
        raise ValueError("readonly behavior audit native read probe did not pass")
    negative = normalized_records["readonly_negative_probe"]
    if negative["timed_out"] or negative["returncode"] == 0:
        raise ValueError("readonly behavior audit negative mutation probe was not denied")
    for record in (
        normalized_records["cli_anything_self_check"],
        normalized_records["target_native_e2e"],
        native_read,
    ):
        output_errors = _provider_output_validation_errors(record["stdout"], capability)
        if output_errors:
            raise ValueError(
                "readonly behavior audit output schema validation failed: "
                + "; ".join(output_errors)
            )
    normalized_result = copy.deepcopy(result)
    normalized_result["evidence"] = normalized_evidence
    return result_path, normalized_result, normalized_evidence


def issue_readonly_behavior_audit_receipt(
    provider_observation: Mapping[str, Any], target: Mapping[str, Any]
) -> dict[str, Any]:
    """Reject the former caller-evidence sealing surface.

    The adapter is intentionally not an audit authority.  Callers must invoke
    ``run_readonly_behavior_audit`` so its internal controlled runner performs
    the real probes and returns a process-bound execution record.
    """

    del provider_observation, target
    raise ValueError(
        "adapter cannot issue a readonly behavior audit receipt from caller evidence; "
        "the controlled readonly audit runner is required"
    )


def run_readonly_behavior_audit(
    provider_observation: Mapping[str, Any], target: Mapping[str, Any]
) -> dict[str, Any]:
    """Execute the fixed internal audit suite and register its validated record."""

    challenge, capability, _, paths = _prepare_readonly_audit_challenge(
        provider_observation, target
    )
    raw_receipt = _READONLY_AUDIT_RUNNER.run_audit(
        challenge=copy.deepcopy(challenge),
        capability=copy.deepcopy(capability),
        implementation_root=str(paths["implementation_root"]),
    )
    if not isinstance(raw_receipt, Mapping) or "execution_token" in raw_receipt:
        raise ValueError("controlled readonly audit runner returned a malformed execution record")
    raw_receipt = copy.deepcopy(dict(raw_receipt))
    raw_receipt["execution_token"] = secrets.token_urlsafe(32)
    receipt, _ = _validate_readonly_behavior_audit_receipt(
        raw_receipt,
        challenge=challenge,
        capability=capability,
        implementation_root=paths["implementation_root"],
        require_registered=False,
    )
    _register_audit_execution(receipt)
    return receipt


def _validate_readonly_behavior_audit_receipt(
    raw: Any,
    *,
    challenge: Mapping[str, Any],
    capability: Mapping[str, Any],
    implementation_root: Path,
    require_registered: bool = True,
) -> tuple[dict[str, Any], str]:
    required = {
        "schema_version",
        "receipt_type",
        "execution_mode",
        "challenge",
        "challenge_sha256",
        "audit_result_path",
        "audit_result_sha256",
        "commands_covered",
        "checks",
        "evidence",
        "evidence_sha256",
        "execution_token",
    }
    if not isinstance(raw, Mapping) or set(raw) != required:
        raise ValueError("canonical readonly behavior audit receipt is missing or malformed")
    receipt = copy.deepcopy(dict(raw))
    execution_token = str(receipt.get("execution_token") or "")
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", execution_token) is None:
        raise ValueError("readonly behavior audit execution token is malformed")
    if (
        receipt.get("schema_version") != SCHEMA_VERSION
        or receipt.get("receipt_type") != "wuyong-cli-readonly-behavior-audit"
        or receipt.get("execution_mode")
        != "adapter-internal-kernel-sandboxed-runner"
        or receipt.get("challenge") != challenge
        or receipt.get("challenge_sha256") != _canonical_digest(challenge)
    ):
        raise ValueError("readonly behavior audit receipt challenge identity changed")
    result_path, result, evidence = _validate_readonly_audit_result(
        receipt.get("audit_result_path"),
        challenge=challenge,
        capability=capability,
        implementation_root=implementation_root,
    )
    if (
        receipt.get("audit_result_sha256") != _sha256_file(result_path)
        or receipt.get("commands_covered") != result["commands_covered"]
        or receipt.get("checks") != result["checks"]
        or receipt.get("evidence") != evidence
        or receipt.get("evidence_sha256") != _canonical_digest(evidence)
    ):
        raise ValueError("readonly behavior audit evidence/result binding changed")
    if require_registered and not _is_registered_audit_execution(receipt):
        raise ValueError(
            "readonly behavior audit execution record was not produced by the current "
            "adapter-controlled run"
        )
    return receipt, _canonical_digest(receipt)


def issue_tool_capability_receipt(
    provider_observation: Mapping[str, Any], target: Mapping[str, Any]
) -> dict[str, Any]:
    """Issue a process-local integrity receipt for one observed readonly target.

    Caller declarations remain proposals.  This seal binds an audit execution
    registered by the current adapter process to the provider receipt/HARNESS,
    generation input, executable bytes, fixed readonly command semantics,
    output schema, validation, and rollback.  It is not an independent host
    cryptographic authority and cannot be rehydrated across process restart.
    """

    if (
        provider_observation.get("provider_id") != PROVIDER_ID
        or provider_observation.get("status") not in {"present", "installed"}
        or provider_observation.get("identity_status") != "verified"
        or provider_observation.get("installed_version") != _PROVIDER_TRUST.TRUSTED_CLI_VERSION
    ):
        raise ValueError("canonical verified CLI-Anything provider observation is required")
    provider_details = _canonical_provider_details(
        provider_observation.get("provider_receipt_path"),
        provider_observation.get("provider_receipt_sha256"),
    )
    paths = _resolve_capability_paths(target)
    target_id = str(target.get("target_id") or "")
    target_version = str(target.get("target_version") or "")
    if not target_id or not target_version or target.get("capability_version") != SCHEMA_VERSION:
        raise ValueError("target identity/version is incomplete")
    capability = _normalize_tool_capability(
        target.get("tool_capability_proposal"),
        executable_roots=paths["executable_roots"],
        provider_version=_PROVIDER_TRUST.TRUSTED_CLI_VERSION,
        target_id=target_id,
        target_version=target_version,
        provider_receipt_sha256=provider_details["receipt_sha256"],
        expected_trust_state="proposed",
    )
    if capability["commands"] != TRUSTED_READONLY_COMMAND_SEMANTICS:
        raise ValueError("tool capability command semantics are not in the readonly authority allowlist")
    if any(
        specification.get("side_effect_class") != "readonly"
        or specification.get("idempotency") != "readonly"
        for specification in capability["commands"].values()
    ):
        raise ValueError("tool capability readonly classification is not authority-derived")

    audit_challenge = _readonly_audit_challenge(
        provider_details=provider_details,
        paths=paths,
        target_id=target_id,
        target_version=target_version,
        capability=capability,
    )
    readonly_audit_receipt, readonly_audit_receipt_sha256 = (
        _validate_readonly_behavior_audit_receipt(
            target.get("readonly_behavior_audit_receipt"),
            challenge=audit_challenge,
            capability=capability,
            implementation_root=paths["implementation_root"],
        )
    )

    harness_path = Path(provider_details["root"]) / "references" / "HARNESS.md"
    harness_sha256 = str(provider_details["live_files"]["references/HARNESS.md"])
    capability_sha256 = _canonical_digest(capability)
    command_semantics = copy.deepcopy(capability["commands"])
    validation_contract = copy.deepcopy(capability["validation_command"])
    rollback_contract = {
        "dry_run": copy.deepcopy(capability["dry_run"]),
        "undo_or_backup": copy.deepcopy(capability["undo_or_backup"]),
    }
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "receipt_type": "wuyong-tool-capability-authority",
        "authority": "wuyong-cli-provider-adapter-runtime",
        "provider": {
            "provider_id": PROVIDER_ID,
            "provider_version": _PROVIDER_TRUST.TRUSTED_CLI_VERSION,
            "provider_commit": _PROVIDER_TRUST.TRUSTED_CLI_COMMIT,
            "provider_receipt_path": str(provider_details["receipt_path"]),
            "provider_receipt_sha256": provider_details["receipt_sha256"],
        },
        "target": {
            "target_id": target_id,
            "target_version": target_version,
            "executable_path": str(paths["executable_input"]),
            "target_realpath": str(paths["executable_realpath"]),
            "executable_sha256": _sha256_file(paths["executable_realpath"]),
        },
        "generation": {
            "input_path": str(paths["generation_input"]),
            "input_sha256": _sha256_file(paths["generation_input"]),
            "harness_path": str(harness_path.resolve(strict=True)),
            "harness_sha256": harness_sha256,
            "harness_provenance": (
                f"{PROVIDER_ID}@{_PROVIDER_TRUST.TRUSTED_CLI_COMMIT}:references/HARNESS.md"
            ),
        },
        "tool_capability": capability,
        "tool_capability_sha256": capability_sha256,
        "command_semantic_template": command_semantics,
        "command_semantic_template_sha256": _canonical_digest(command_semantics),
        "output_schema_sha256": _canonical_digest(capability["output_schema"]),
        "validation_contract": validation_contract,
        "validation_contract_sha256": _canonical_digest(validation_contract),
        "rollback_contract": rollback_contract,
        "rollback_contract_sha256": _canonical_digest(rollback_contract),
        "readonly_behavior_audit_receipt": readonly_audit_receipt,
        "readonly_behavior_audit_receipt_sha256": readonly_audit_receipt_sha256,
    }
    receipt["authority_hmac"] = _capability_seal(receipt)
    return receipt


def _validate_tool_capability_receipt(
    raw: Any,
    *,
    provider_details: Mapping[str, Any],
    paths: Mapping[str, Any],
    target_id: str,
    target_version: str,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    required_fields = {
        "schema_version",
        "receipt_type",
        "authority",
        "provider",
        "target",
        "generation",
        "tool_capability",
        "tool_capability_sha256",
        "command_semantic_template",
        "command_semantic_template_sha256",
        "output_schema_sha256",
        "validation_contract",
        "validation_contract_sha256",
        "rollback_contract",
        "rollback_contract_sha256",
        "readonly_behavior_audit_receipt",
        "readonly_behavior_audit_receipt_sha256",
        "authority_hmac",
    }
    if not isinstance(raw, Mapping) or set(raw) != required_fields:
        raise ValueError("canonical tool capability authority receipt is missing or malformed")
    receipt = copy.deepcopy(dict(raw))
    supplied_hmac = str(receipt.get("authority_hmac") or "")
    if not supplied_hmac or not hmac.compare_digest(supplied_hmac, _capability_seal(receipt)):
        raise ValueError("tool capability authority receipt HMAC is invalid")
    if (
        receipt.get("schema_version") != SCHEMA_VERSION
        or receipt.get("receipt_type") != "wuyong-tool-capability-authority"
        or receipt.get("authority") != "wuyong-cli-provider-adapter-runtime"
    ):
        raise ValueError("tool capability authority receipt identity is invalid")
    expected_provider = {
        "provider_id": PROVIDER_ID,
        "provider_version": _PROVIDER_TRUST.TRUSTED_CLI_VERSION,
        "provider_commit": _PROVIDER_TRUST.TRUSTED_CLI_COMMIT,
        "provider_receipt_path": str(provider_details["receipt_path"]),
        "provider_receipt_sha256": str(provider_details["receipt_sha256"]),
    }
    if receipt.get("provider") != expected_provider:
        raise ValueError("tool capability receipt provider binding changed")
    target_binding = receipt.get("target")
    expected_target = {
        "target_id": target_id,
        "target_version": target_version,
        "executable_path": str(paths["executable_input"]),
        "target_realpath": str(paths["executable_realpath"]),
        "executable_sha256": _sha256_file(paths["executable_realpath"]),
    }
    if target_binding != expected_target:
        raise ValueError("tool capability receipt executable identity/hash binding changed")
    generation = receipt.get("generation")
    if not isinstance(generation, Mapping):
        raise ValueError("tool capability generation provenance is missing")
    input_path = _assert_no_path_indirection(
        str(generation.get("input_path") or ""), "receipt generation input"
    ).resolve(strict=True)
    harness_path = _assert_no_path_indirection(
        str(generation.get("harness_path") or ""), "receipt provider harness"
    ).resolve(strict=True)
    expected_harness = Path(provider_details["root"]) / "references" / "HARNESS.md"
    if (
        input_path != paths["generation_input"]
        or generation.get("input_sha256") != _sha256_file(input_path)
        or harness_path != expected_harness.resolve(strict=True)
        or generation.get("harness_sha256") != provider_details["live_files"]["references/HARNESS.md"]
        or generation.get("harness_sha256") != _sha256_file(harness_path)
        or generation.get("harness_provenance")
        != f"{PROVIDER_ID}@{_PROVIDER_TRUST.TRUSTED_CLI_COMMIT}:references/HARNESS.md"
    ):
        raise ValueError("tool capability generation/HARNESS provenance changed")
    capability = _normalize_tool_capability(
        receipt.get("tool_capability"),
        executable_roots=list(paths["executable_roots"]),
        provider_version=_PROVIDER_TRUST.TRUSTED_CLI_VERSION,
        target_id=target_id,
        target_version=target_version,
        provider_receipt_sha256=str(provider_details["receipt_sha256"]),
        expected_trust_state="verified",
    )
    capability_sha256 = _canonical_digest(capability)
    command_semantics = copy.deepcopy(capability["commands"])
    validation_contract = copy.deepcopy(capability["validation_command"])
    rollback_contract = {
        "dry_run": copy.deepcopy(capability["dry_run"]),
        "undo_or_backup": copy.deepcopy(capability["undo_or_backup"]),
    }
    audit_challenge = _readonly_audit_challenge(
        provider_details=provider_details,
        paths=paths,
        target_id=target_id,
        target_version=target_version,
        capability=capability,
    )
    readonly_audit_receipt, readonly_audit_receipt_sha256 = (
        _validate_readonly_behavior_audit_receipt(
            receipt.get("readonly_behavior_audit_receipt"),
            challenge=audit_challenge,
            capability=capability,
            implementation_root=paths["implementation_root"],
        )
    )
    if (
        capability_sha256 != receipt.get("tool_capability_sha256")
        or command_semantics != TRUSTED_READONLY_COMMAND_SEMANTICS
        or receipt.get("command_semantic_template") != command_semantics
        or receipt.get("command_semantic_template_sha256") != _canonical_digest(command_semantics)
        or receipt.get("output_schema_sha256") != _canonical_digest(capability["output_schema"])
        or receipt.get("validation_contract") != validation_contract
        or receipt.get("validation_contract_sha256") != _canonical_digest(validation_contract)
        or receipt.get("rollback_contract") != rollback_contract
        or receipt.get("rollback_contract_sha256") != _canonical_digest(rollback_contract)
        or receipt.get("readonly_behavior_audit_receipt") != readonly_audit_receipt
        or receipt.get("readonly_behavior_audit_receipt_sha256")
        != readonly_audit_receipt_sha256
    ):
        raise ValueError("tool capability receipt semantic/schema/validation/rollback binding changed")
    return capability, receipt, _canonical_digest(receipt)


def _policy_binding(policy_decision: Mapping[str, Any]) -> str:
    material = {
        "decision": policy_decision.get("decision"),
        "decision_id": policy_decision.get("decision_id"),
        "allowed_actions": sorted(str(item) for item in policy_decision.get("allowed_actions") or []),
        "allowed_target_ids": sorted(str(item) for item in policy_decision.get("allowed_target_ids") or []),
        "allowed_tool_capabilities": sorted(
            str(item) for item in policy_decision.get("allowed_tool_capabilities") or []
        ),
        "allowed_tool_capability_sha256": sorted(
            str(item) for item in policy_decision.get("allowed_tool_capability_sha256") or []
        ),
        "allowed_tool_capability_receipt_sha256": sorted(
            str(item)
            for item in policy_decision.get("allowed_tool_capability_receipt_sha256") or []
        ),
        "forbidden_actions": sorted(str(item) for item in policy_decision.get("forbidden_actions") or []),
    }
    return _canonical_digest(material)


def build_handshake(
    provider_observation: Mapping[str, Any],
    target: Mapping[str, Any],
    policy_decision: Mapping[str, Any],
    runtime_observation_contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Verify provider identity and freeze canonical target boundaries."""

    result = _base_handshake(provider_observation, target)
    if provider_observation.get("provider_id") != PROVIDER_ID:
        result["status"] = "quarantined"
        result["reasons"] = ["provider-id-mismatch"]
        return result
    if provider_observation.get("status") not in {"present", "installed"}:
        result["status"] = "missing"
        result["reasons"] = ["provider-missing"]
        return result
    if provider_observation.get("identity_status") != "verified":
        result["status"] = "quarantined"
        result["reasons"] = ["provider-identity-unverified"]
        return result
    if policy_decision.get("decision") != "allow":
        result["status"] = "blocked"
        result["reasons"] = ["policy-decision-not-allow"]
        return result
    if runtime_observation_contract.get("status") != "pass":
        result["status"] = "blocked"
        result["reasons"] = ["runtime-observation-contract-not-pass"]
        return result
    if target.get("capability_version") != SCHEMA_VERSION:
        result["status"] = "quarantined"
        result["reasons"] = ["target-capability-version-incompatible"]
        return result
    if not str(policy_decision.get("decision_id") or "").strip():
        result["status"] = "blocked"
        result["reasons"] = ["policy-decision-id-missing"]
        return result
    if str(target.get("target_id") or "") not in {
        str(item) for item in policy_decision.get("allowed_target_ids") or []
    }:
        result["status"] = "blocked"
        result["reasons"] = ["target-not-authorized-by-policy"]
        return result

    provider_version = str(provider_observation.get("installed_version") or "").strip()
    target_id = str(target.get("target_id") or "").strip()
    target_version = str(target.get("target_version") or "").strip()
    if not provider_version or not target_version:
        result["status"] = "quarantined"
        result["reasons"] = ["provider-or-target-version-missing"]
        return result
    try:
        provider_details = _canonical_provider_details(
            provider_observation.get("provider_receipt_path"),
            provider_observation.get("provider_receipt_sha256"),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        result["status"] = "quarantined"
        result["reasons"] = [f"provider-receipt-validation-failed:{type(exc).__name__}"]
        return result
    if provider_version != _PROVIDER_TRUST.TRUSTED_CLI_VERSION:
        result["status"] = "quarantined"
        result["reasons"] = ["provider-version-does-not-match-canonical-receipt"]
        return result

    try:
        paths = _resolve_capability_paths(target)
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        result["status"] = "quarantined"
        result["reasons"] = [f"target-resolution-failed:{type(exc).__name__}"]
        return result
    try:
        tool_capability, capability_receipt, capability_receipt_sha256 = (
            _validate_tool_capability_receipt(
                target.get("tool_capability_receipt"),
                provider_details=provider_details,
                paths=paths,
                target_id=target_id,
                target_version=target_version,
            )
        )
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        result["status"] = "quarantined"
        result["reasons"] = [
            f"target-capability-receipt-validation-failed:{type(exc).__name__}"
        ]
        return result

    executable_input = paths["executable_input"]
    executable_realpath = paths["executable_realpath"]
    implementation_root = paths["implementation_root"]
    cwd_input = paths["cwd_input"]
    cwd_realpath = paths["cwd_realpath"]
    executable_roots = paths["executable_roots"]
    allowed_paths = paths["allowed_paths"]

    if not executable_roots or not any(_inside(executable_realpath, root) for root in executable_roots):
        result["status"] = "quarantined"
        result["reasons"] = ["executable-outside-allowed-roots"]
        return result
    if not _inside(cwd_realpath, implementation_root):
        result["status"] = "quarantined"
        result["reasons"] = ["cwd-outside-implementation-root"]
        return result
    if not allowed_paths or not any(_inside(cwd_realpath, root) for root in allowed_paths):
        result["status"] = "quarantined"
        result["reasons"] = ["cwd-outside-allowed-paths"]
        return result
    if tool_capability["capability_id"] not in {
        str(item) for item in policy_decision.get("allowed_tool_capabilities") or []
    }:
        result["status"] = "blocked"
        result["reasons"] = ["tool-capability-not-authorized-by-policy"]
        return result
    tool_capability_sha256 = _canonical_digest(tool_capability)
    if tool_capability_sha256 not in {
        str(item) for item in policy_decision.get("allowed_tool_capability_sha256") or []
    }:
        result["status"] = "blocked"
        result["reasons"] = ["tool-capability-sha-not-authorized-by-policy"]
        return result
    if capability_receipt_sha256 not in {
        str(item)
        for item in policy_decision.get("allowed_tool_capability_receipt_sha256") or []
    }:
        result["status"] = "blocked"
        result["reasons"] = ["tool-capability-receipt-sha-not-authorized-by-policy"]
        return result
    result.update(
        {
            "status": "ready",
            "runnable": True,
            "reasons": [],
            "executable_path": str(executable_input),
            "target_realpath": str(executable_realpath),
            "target_version": target_version,
            "executable_sha256": _sha256_file(executable_realpath),
            "cwd": str(cwd_input),
            "cwd_realpath": str(cwd_realpath),
            "implementation_root": str(implementation_root),
            "allowed_executable_roots": [str(item) for item in executable_roots],
            "allowed_paths": [str(item) for item in allowed_paths],
            "policy_decision": "allow",
            "runtime_observation_contract_id": str(runtime_observation_contract.get("contract_id") or ""),
            "provider_receipt_path": str(provider_details["receipt_path"]),
            "provider_receipt_sha256": str(provider_details["receipt_sha256"]),
            "tool_capability": tool_capability,
            "tool_capability_sha256": tool_capability_sha256,
            "tool_capability_receipt": capability_receipt,
            "tool_capability_receipt_sha256": capability_receipt_sha256,
            "policy_decision_id": str(policy_decision["decision_id"]),
            "policy_binding_sha256": _policy_binding(policy_decision),
        }
    )
    return result


def _validate_argv(argv: Any, field: str) -> list[str]:
    if not isinstance(argv, list):
        raise ValueError(f"{field} must be an array")
    result: list[str] = []
    for value in argv:
        if not isinstance(value, str) or "\x00" in value:
            raise ValueError(f"{field} must contain NUL-free strings")
        result.append(value)
    return result


def _safe_environment(
    request: Mapping[str, Any], private_temp: Path | None = None
) -> dict[str, str]:
    requested = request.get("environment") or {}
    if not isinstance(requested, Mapping):
        raise ValueError("environment must be an object")
    for raw_key in requested:
        key = str(raw_key)
        if (
            key not in REQUEST_ENVIRONMENT_KEYS
            or SECRET_KEY_PATTERN.search(key)
            or FORBIDDEN_ENVIRONMENT_PATTERN.search(key)
        ):
            raise ValueError(f"environment key is not allowed: {key}")
    result: dict[str, str] = {
        key: str(os.environ[key])
        for key in sorted(SAFE_ENVIRONMENT_KEYS)
        if key in os.environ
        and not SECRET_KEY_PATTERN.search(key)
        and not FORBIDDEN_ENVIRONMENT_PATTERN.search(key)
    }
    for key, value in requested.items():
        result[str(key)] = str(value)
    result["CLI_HUB_NO_ANALYTICS"] = "1"
    if private_temp is not None:
        for key in PRIVATE_TEMP_KEYS:
            result[key] = str(private_temp)
    return result


def _validate_path_arguments(args: list[str], indexes: Any, cwd: Path, allowed_paths: list[Path]) -> None:
    if not isinstance(indexes, list):
        raise ValueError("path_argument_indexes must be an array")
    declared = set(indexes)
    for index, value in enumerate(args):
        if Path(value).expanduser().is_absolute() and index not in declared:
            raise ValueError(f"undeclared absolute path argument {index}")
    for index in indexes:
        if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index >= len(args):
            raise ValueError("path argument index is invalid")
        candidate = Path(args[index]).expanduser()
        if not candidate.is_absolute():
            candidate = cwd / candidate
        candidate = _assert_no_path_indirection(candidate, f"path argument {index}")
        realpath = candidate.resolve(strict=False)
        if not any(_inside(realpath, root) for root in allowed_paths):
            raise ValueError(f"path argument {index} escapes allowed paths")


def _validate_argument_patterns(values: list[str], patterns: list[str], field: str) -> None:
    if len(values) != len(patterns):
        raise ValueError(f"{field} does not match tool capability argument count")
    for index, (value, pattern) in enumerate(zip(values, patterns)):
        if re.fullmatch(pattern, value) is None:
            raise ValueError(f"{field} argument {index} violates tool capability")


def _command_capability(
    args: list[str],
    tool_capability: Mapping[str, Any],
    *,
    operation: str,
    side_effect_class: str,
    path_argument_indexes: list[int],
) -> Mapping[str, Any]:
    if not args:
        raise ValueError("args must include a tool capability command")
    specification = (tool_capability.get("commands") or {}).get(args[0])
    if not isinstance(specification, Mapping):
        raise ValueError(f"command is not declared by tool capability: {args[0]}")
    if specification.get("operation") != operation:
        raise ValueError("operation does not match tool capability")
    if specification.get("side_effect_class") != side_effect_class:
        raise ValueError("side_effect_class does not match tool capability")
    expected_indexes = list(specification.get("path_argument_indexes") or [])
    if path_argument_indexes != expected_indexes:
        raise ValueError("path_argument_indexes do not match tool capability")
    _validate_argument_patterns(
        args[1:], list(specification.get("argument_patterns") or []), "command"
    )
    return specification


def _validate_postcondition(argv: list[str], tool_capability: Mapping[str, Any]) -> list[str]:
    if not argv:
        return []
    executable = Path(argv[0]).expanduser()
    if not executable.is_absolute():
        raise ValueError("postcondition executable must be absolute")
    unresolved = _assert_no_path_indirection(executable, "postcondition executable")
    realpath = unresolved.resolve(strict=True)
    specification = tool_capability.get("validation_command")
    if not isinstance(specification, Mapping):
        raise ValueError("validation command is not declared by tool capability")
    declared = list(specification.get("argv") or [])
    normalized = [str(realpath), *argv[1:]]
    if normalized != declared:
        raise ValueError("postcondition does not match tool capability validation_command")
    return normalized


def build_invocation(
    handshake: Mapping[str, Any], request: Mapping[str, Any], policy_decision: Mapping[str, Any]
) -> dict[str, Any]:
    if handshake.get("status") != "ready" or handshake.get("runnable") is not True:
        raise ValueError("CLI provider handshake is not ready")
    if policy_decision.get("decision") != "allow":
        raise ValueError("Policy Decision must allow CLI invocation")
    allowed_actions = {str(item) for item in policy_decision.get("allowed_actions") or []}
    if not {"debug-cli", "runtime-observation"}.issubset(allowed_actions):
        raise ValueError("Policy Decision lacks debug-cli runtime-observation actions")
    if _policy_binding(policy_decision) != handshake.get("policy_binding_sha256"):
        raise ValueError("Policy Decision binding changed after handshake")
    _validate_provider_receipt(
        handshake.get("provider_receipt_path"), handshake.get("provider_receipt_sha256")
    )

    operation = str(request.get("operation") or "")
    if operation not in ALLOWED_OPERATIONS:
        raise ValueError(f"operation must be one of {sorted(ALLOWED_OPERATIONS)}")
    side_effect_class = str(request.get("side_effect_class") or "readonly")
    if side_effect_class not in SIDE_EFFECT_CLASSES:
        raise ValueError("side_effect_class is unsupported")

    args = _validate_argv(request.get("args"), "args")
    cwd = _resolved(str(handshake["cwd"]))
    allowed_paths = [_resolved(item) for item in handshake.get("allowed_paths") or []]
    path_argument_indexes = request.get("path_argument_indexes", [])
    if not isinstance(path_argument_indexes, list):
        raise ValueError("path_argument_indexes must be an array")
    tool_capability = copy.deepcopy(dict(handshake.get("tool_capability") or {}))
    if _canonical_digest(tool_capability) != handshake.get("tool_capability_sha256"):
        raise ValueError("handshake tool capability integrity mismatch")
    capability_receipt = copy.deepcopy(dict(handshake.get("tool_capability_receipt") or {}))
    if (
        not capability_receipt
        or _canonical_digest(capability_receipt)
        != handshake.get("tool_capability_receipt_sha256")
        or not hmac.compare_digest(
            str(capability_receipt.get("authority_hmac") or ""),
            _capability_seal(capability_receipt),
        )
        or capability_receipt.get("tool_capability_sha256")
        != handshake.get("tool_capability_sha256")
    ):
        raise ValueError("handshake tool capability authority receipt integrity mismatch")
    _validate_path_arguments(args, path_argument_indexes, cwd, allowed_paths)
    command_specification = _command_capability(
        args,
        tool_capability,
        operation=operation,
        side_effect_class=side_effect_class,
        path_argument_indexes=path_argument_indexes,
    )
    if command_specification.get("idempotency") != "readonly" or side_effect_class != "readonly":
        raise ValueError(
            "mutating CLI autonomy is disabled; adapter is readonly-only without kernel handle locks"
        )
    executable_roots = [_resolved(item) for item in handshake.get("allowed_executable_roots") or []]
    postcondition = _validate_postcondition(
        _validate_argv(request.get("postcondition_argv", []), "postcondition_argv"), tool_capability
    )

    timeout = request.get("timeout_seconds", 30)
    capability_timeout = int((tool_capability.get("timeout") or {}).get("maximum_seconds") or 0)
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int)
        or not 1 <= timeout <= min(MAX_TIMEOUT_SECONDS, capability_timeout)
    ):
        raise ValueError(f"timeout_seconds must be between 1 and {MAX_TIMEOUT_SECONDS}")
    artifact_input = _assert_no_path_indirection(
        str(request.get("artifact_root") or ""), "artifact root"
    )
    artifact_root = artifact_input.resolve(strict=False)
    implementation_root = _resolved(str(handshake["implementation_root"]))
    if not _inside(artifact_root, implementation_root):
        raise ValueError("artifact_root must be inside implementation_root")

    forbidden = _unique_strings([*(policy_decision.get("forbidden_actions") or []), *ALWAYS_FORBIDDEN])
    base_environment = _safe_environment(request)
    material = {
        "handshake_id": handshake["handshake_id"],
        "operation": operation,
        "argv": [handshake["target_realpath"], *args],
        "cwd": handshake["cwd_realpath"],
        "environment": base_environment,
        "timeout_seconds": timeout,
        "artifact_root": str(artifact_root),
        "side_effect_class": side_effect_class,
        "postcondition_argv": postcondition,
        "provider_receipt_path": handshake["provider_receipt_path"],
        "provider_receipt_sha256": handshake["provider_receipt_sha256"],
        "tool_capability_sha256": handshake["tool_capability_sha256"],
        "tool_capability_receipt_sha256": handshake["tool_capability_receipt_sha256"],
        "policy_binding_sha256": handshake["policy_binding_sha256"],
        "autonomy_scope": AUTONOMY_EXECUTION_SCOPE,
    }
    invocation_id = _identifier("ci", material)
    artifact_directory = artifact_root / "cli-anything" / invocation_id
    private_temp = artifact_directory / "private-temp"
    environment = _safe_environment(request, private_temp)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "invocation_id": invocation_id,
        "handshake_id": str(handshake["handshake_id"]),
        "provider_id": PROVIDER_ID,
        "provider_version": str(handshake["provider_version"]),
        "provider_status": "verified-ready",
        "target_id": str(handshake["target_id"]),
        "target_version": str(handshake["target_version"]),
        "operation": operation,
        "executable_path": str(handshake["executable_path"]),
        "target_realpath": str(handshake["target_realpath"]),
        "executable_sha256": str(handshake["executable_sha256"]),
        "cwd": str(handshake["cwd"]),
        "cwd_realpath": str(handshake["cwd_realpath"]),
        "implementation_root": str(handshake["implementation_root"]),
        "generation_input_path": str(
            capability_receipt["generation"]["input_path"]
        ),
        "allowed_executable_roots": [str(item) for item in executable_roots],
        "allowed_paths": [str(item) for item in allowed_paths],
        "argv": [str(handshake["target_realpath"]), *args],
        "path_argument_indexes": list(path_argument_indexes),
        "environment": environment,
        "timeout_seconds": timeout,
        "artifact_root": str(artifact_root),
        "artifact_directory": str(artifact_directory),
        "side_effect_class": side_effect_class,
        "postcondition_argv": postcondition,
        "provider_receipt_path": str(handshake["provider_receipt_path"]),
        "provider_receipt_sha256": str(handshake["provider_receipt_sha256"]),
        "tool_capability": tool_capability,
        "tool_capability_sha256": str(handshake["tool_capability_sha256"]),
        "tool_capability_receipt": capability_receipt,
        "tool_capability_receipt_sha256": str(
            handshake["tool_capability_receipt_sha256"]
        ),
        "policy_decision_id": str(handshake["policy_decision_id"]),
        "policy_binding_sha256": str(handshake["policy_binding_sha256"]),
        "policy_decision": "allow",
        "forbidden_actions": forbidden,
        "execution_model": "structured-argv-host-mediated",
        "autonomy_scope": AUTONOMY_EXECUTION_SCOPE,
        "shell": False,
        "completion_authority": "Verification Gate",
        "completion_claim_allowed": False,
    }
    payload["integrity_hmac"] = _seal(payload)
    return payload


def _redact_output(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    else:
        text = str(value)
    text = OUTPUT_SECRET_PATTERN.sub(
        lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", text
    )
    text = re.sub(
        r"(?i)(\bAuthorization\s*:\s*Bearer\s+)[A-Za-z0-9._~+\-/=]+",
        r"\1[REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)(https?://)[^\s/:@]+:[^\s/@]+@",
        r"\1[REDACTED]@",
        text,
    )
    text = re.sub(
        r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b",
        "[REDACTED-JWT]",
        text,
    )
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_OUTPUT_BYTES:
        text = encoded[:MAX_OUTPUT_BYTES].decode("utf-8", errors="ignore") + "\n[OUTPUT TRUNCATED]\n"
    return text


def _provider_output_validation_errors(
    value: Any, tool_capability: Mapping[str, Any]
) -> list[str]:
    if isinstance(value, bytes):
        try:
            text = value.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            return ["provider output is not valid UTF-8"]
    else:
        text = str(value or "")
    if len(text.encode("utf-8")) > MAX_OUTPUT_BYTES or "[OUTPUT TRUNCATED]" in text:
        return ["provider output exceeds the bounded JSON limit"]

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON field: {key}")
            result[key] = item
        return result

    def reject_non_finite(value: str) -> Any:
        raise ValueError(f"non-finite JSON number: {value}")

    try:
        decoded = json.loads(
            text,
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_non_finite,
        )
    except (RecursionError, TypeError, ValueError) as exc:
        return [f"provider output is not one complete JSON document: {exc}"]
    if not isinstance(decoded, Mapping):
        return ["provider output must be a JSON object"]
    json_output = tool_capability.get("json_output") or {}
    version_field = str(json_output.get("schema_version_field") or "")
    expected_version = str(json_output.get("schema_version") or "")
    if decoded.get(version_field) != expected_version:
        return ["provider output schema version does not match ToolCapability"]
    schema = tool_capability.get("output_schema")
    problems = _validate_json_instance(decoded, schema, "$")
    if problems:
        return problems

    def contains_secret_field(item: Any) -> bool:
        if isinstance(item, Mapping):
            return any(
                SECRET_KEY_PATTERN.search(str(key)) or contains_secret_field(child)
                for key, child in item.items()
            )
        if isinstance(item, list):
            return any(contains_secret_field(child) for child in item)
        return False

    if (
        contains_secret_field(decoded)
        or OUTPUT_SECRET_PATTERN.search(text)
        or re.search(r"(?i)\bAuthorization\s*:\s*Bearer\s+", text)
        or re.search(r"(?i)https?://[^\s/:@]+:[^\s/@]+@", text)
        or re.search(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b", text)
    ):
        return ["provider output violates secrets_policy"]
    return []


def _quarantined_output_result(
    invocation: Mapping[str, Any], paths: Mapping[str, str], problems: Iterable[str]
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "invocation_id": invocation["invocation_id"],
        "status": "quarantined_output",
        "exit_code": 0,
        "replay_allowed": False,
        "completion_claim_allowed": False,
        "next_action": "inspect-quarantined-output-and-reverify-boundaries",
        "quarantine_reasons": [str(item)[:512] for item in problems][:20],
        "artifact_paths": dict(paths),
    }


def _write_atomic(path: Path, text: str) -> None:
    parent = _assert_no_path_indirection(path.parent, "artifact output directory")
    if not parent.is_dir():
        raise ValueError("artifact output directory is not prepared")
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _artifact_paths(invocation: Mapping[str, Any]) -> dict[str, str]:
    directory = _absolute_unresolved(str(invocation["artifact_directory"]))
    root = _absolute_unresolved(str(invocation["artifact_root"]))
    if not _inside(directory, root):
        raise ValueError("artifact directory escapes artifact root")
    return {
        "stdout": str(directory / "stdout.log"),
        "stderr": str(directory / "stderr.log"),
        "postcondition_stdout": str(directory / "postcondition-stdout.log"),
        "postcondition_stderr": str(directory / "postcondition-stderr.log"),
    }


def _validate_execution_invocation(invocation: Mapping[str, Any]) -> tuple[Path, dict[str, str]]:
    supplied_seal = str(invocation.get("integrity_hmac") or "")
    if not supplied_seal or not hmac.compare_digest(supplied_seal, _seal(invocation)):
        raise ValueError("invocation integrity check failed")
    schema_path = Path(__file__).resolve().parents[1] / "schemas" / "wuyong-cli-invocation.schema.json"
    problems = validate_invocation(invocation, schema_path)
    if problems:
        raise ValueError("invocation schema validation failed: " + "; ".join(problems))
    if invocation.get("shell") is not False or invocation.get("policy_decision") != "allow":
        raise ValueError("invocation is not admitted")
    if invocation.get("autonomy_scope") != AUTONOMY_EXECUTION_SCOPE:
        raise ValueError("invocation autonomy scope is not readonly mechanical scope")
    if invocation.get("side_effect_class") != "readonly":
        raise ValueError("mutating CLI autonomy is disabled")

    provider_details = _canonical_provider_details(
        invocation.get("provider_receipt_path"), invocation.get("provider_receipt_sha256")
    )

    tool_capability = invocation.get("tool_capability")
    if not isinstance(tool_capability, Mapping):
        raise ValueError("invocation tool capability is missing")
    if _canonical_digest(tool_capability) != invocation.get("tool_capability_sha256"):
        raise ValueError("invocation tool capability integrity mismatch")
    capability_receipt = invocation.get("tool_capability_receipt")
    if (
        not isinstance(capability_receipt, Mapping)
        or _canonical_digest(capability_receipt)
        != invocation.get("tool_capability_receipt_sha256")
    ):
        raise ValueError("invocation tool capability receipt integrity mismatch")

    capability_target = {
        "executable_path": invocation["executable_path"],
        "implementation_root": invocation["implementation_root"],
        "cwd": invocation["cwd"],
        "allowed_executable_roots": invocation.get("allowed_executable_roots") or [],
        "allowed_paths": invocation.get("allowed_paths") or [],
        "generation_input_path": invocation["generation_input_path"],
    }
    capability_paths = _resolve_capability_paths(capability_target)
    verified_capability, _, verified_receipt_sha256 = _validate_tool_capability_receipt(
        capability_receipt,
        provider_details=provider_details,
        paths=capability_paths,
        target_id=str(invocation.get("target_id") or ""),
        target_version=str(invocation.get("target_version") or ""),
    )
    if (
        verified_capability != tool_capability
        or verified_receipt_sha256 != invocation.get("tool_capability_receipt_sha256")
    ):
        raise ValueError("invocation tool capability authority receipt changed")

    target_input = _assert_no_path_indirection(
        str(invocation["executable_path"]), "target executable"
    )
    current_target = target_input.resolve(strict=True)
    if str(current_target) != str(invocation["target_realpath"]):
        raise ValueError("target realpath changed after handshake")
    if _sha256_file(current_target) != invocation.get("executable_sha256"):
        raise ValueError("target executable digest changed after handshake")
    cwd_input = _assert_no_path_indirection(str(invocation["cwd"]), "target cwd")
    current_cwd = cwd_input.resolve(strict=True)
    if str(current_cwd) != str(invocation["cwd_realpath"]):
        raise ValueError("cwd realpath changed after handshake")

    argv = _validate_argv(invocation.get("argv"), "argv")
    if not argv or argv[0] != str(current_target):
        raise ValueError("argv executable does not match admitted target")
    path_indexes = invocation.get("path_argument_indexes")
    if not isinstance(path_indexes, list):
        raise ValueError("path_argument_indexes must be an array")
    _command_capability(
        argv[1:],
        tool_capability,
        operation=str(invocation.get("operation") or ""),
        side_effect_class=str(invocation.get("side_effect_class") or ""),
        path_argument_indexes=path_indexes,
    )
    allowed_paths = []
    for item in invocation.get("allowed_paths") or []:
        path = _assert_no_path_indirection(item, "allowed path").resolve(strict=True)
        allowed_paths.append(path)
    _validate_path_arguments(argv[1:], path_indexes, current_cwd, allowed_paths)

    environment = invocation.get("environment")
    if not isinstance(environment, Mapping):
        raise ValueError("environment must be an object")
    for raw_key, value in environment.items():
        key = str(raw_key)
        if (
            key not in SAFE_ENVIRONMENT_KEYS | set(PRIVATE_TEMP_KEYS)
            or SECRET_KEY_PATTERN.search(key)
            or FORBIDDEN_ENVIRONMENT_PATTERN.search(key)
            or not isinstance(value, str)
        ):
            raise ValueError(f"environment key is not allowed: {key}")

    implementation_root = _assert_no_path_indirection(
        str(invocation["implementation_root"]), "implementation root"
    ).resolve(strict=True)
    for item in invocation.get("allowed_executable_roots") or []:
        _assert_no_path_indirection(item, "allowed executable root").resolve(strict=True)
    artifact_input = _assert_no_path_indirection(str(invocation["artifact_root"]), "artifact root")
    artifact_root = artifact_input.resolve(strict=False)
    if not _inside(artifact_root, implementation_root):
        raise ValueError("artifact_root escapes implementation_root")
    expected_directory = artifact_root / "cli-anything" / str(invocation["invocation_id"])
    if _absolute_unresolved(str(invocation["artifact_directory"])) != expected_directory:
        raise ValueError("artifact_directory does not match invocation identity")
    _assert_no_path_indirection(expected_directory, "artifact directory")
    expected_private_temp = expected_directory / "private-temp"
    _assert_no_path_indirection(expected_private_temp, "private artifact temp directory")
    for key in PRIVATE_TEMP_KEYS:
        if environment.get(key) != str(expected_private_temp):
            raise ValueError(f"{key} must point to the private artifact temp directory")

    postcondition = _validate_argv(invocation.get("postcondition_argv"), "postcondition_argv")
    admitted_postcondition = _validate_postcondition(postcondition, tool_capability)
    if admitted_postcondition:
        specification = tool_capability["validation_command"]
        if _sha256_file(Path(admitted_postcondition[0])) != specification.get("executable_sha256"):
            raise ValueError("postcondition executable digest changed after handshake")
    return current_cwd, _artifact_paths(invocation)


def _prepare_artifact_directory(invocation: Mapping[str, Any]) -> None:
    artifact_root = _assert_no_path_indirection(
        str(invocation["artifact_root"]), "artifact root"
    )
    artifact_root.mkdir(parents=True, exist_ok=True)
    _assert_no_path_indirection(artifact_root, "artifact root")
    container = artifact_root / "cli-anything"
    container.mkdir(mode=0o700, exist_ok=True)
    _assert_no_path_indirection(container, "CLI artifact container")
    directory = _absolute_unresolved(str(invocation["artifact_directory"]))
    try:
        directory.mkdir(mode=0o700, exist_ok=False)
    except FileExistsError as exc:
        raise ValueError("artifact directory must be fresh and exclusively created") from exc
    private_temp = directory / "private-temp"
    private_temp.mkdir(mode=0o700, exist_ok=False)
    _assert_no_path_indirection(directory, "artifact directory")
    _assert_no_path_indirection(private_temp, "private artifact temp directory")


def execute_invocation(
    invocation: Mapping[str, Any], *, runner: Any | None = None
) -> dict[str, Any]:
    """Execute an already admitted invocation and return evidence status only."""

    if not _supports_pinned_autonomous_execution():
        raise RuntimeError(
            "autonomous CLI execution requires Windows file-and-cwd pinned handles; "
            "this host may generate or inspect the invocation contract only"
        )
    current_cwd, paths = _validate_execution_invocation(invocation)
    _prepare_artifact_directory(invocation)
    current_cwd, paths = _validate_execution_invocation(invocation)
    command_runner = _PinnedRunner(runner or SubprocessRunner(), invocation)
    common = {
        "cwd": str(current_cwd),
        "env": copy.deepcopy(dict(invocation.get("environment") or {})),
        "timeout": int(invocation["timeout_seconds"]),
        "shell": False,
    }

    def boundary_problems() -> list[str]:
        try:
            _validate_execution_invocation(invocation)
        except (OSError, RuntimeError, ValueError) as exc:
            return [f"runtime boundary changed before evidence ingestion: {exc}"]
        return []

    try:
        completed = command_runner.run(invocation["argv"], **common)
    except subprocess.TimeoutExpired as exc:
        problems = boundary_problems()
        if problems:
            return _quarantined_output_result(invocation, paths, problems)
        _write_atomic(Path(paths["stdout"]), _redact_output(exc.stdout))
        _write_atomic(Path(paths["stderr"]), _redact_output(exc.stderr))
        return {
            "schema_version": SCHEMA_VERSION,
            "invocation_id": invocation["invocation_id"],
            "status": "unknown_outcome",
            "replay_allowed": False,
            "completion_claim_allowed": False,
            "next_action": "runtime-observation-reconcile",
            "artifact_paths": paths,
        }

    problems = boundary_problems()
    if problems:
        return _quarantined_output_result(invocation, paths, problems)
    _write_atomic(Path(paths["stdout"]), _redact_output(completed.stdout))
    _write_atomic(Path(paths["stderr"]), _redact_output(completed.stderr))
    if int(completed.returncode) != 0:
        return {
            "schema_version": SCHEMA_VERSION,
            "invocation_id": invocation["invocation_id"],
            "status": "failed",
            "exit_code": int(completed.returncode),
            "replay_allowed": invocation.get("side_effect_class") in {"readonly", "idempotent"},
            "completion_claim_allowed": False,
            "next_action": "return-to-bounded-recovery-policy",
            "artifact_paths": paths,
        }

    output_problems = _provider_output_validation_errors(
        completed.stdout, invocation.get("tool_capability") or {}
    )
    if output_problems:
        return _quarantined_output_result(invocation, paths, output_problems)

    postcondition = invocation.get("postcondition_argv") or []
    if not postcondition:
        return {
            "schema_version": SCHEMA_VERSION,
            "invocation_id": invocation["invocation_id"],
            "status": "observation_candidate",
            "exit_code": 0,
            "completion_claim_allowed": False,
            "next_action": "independent-postcondition-required",
            "artifact_paths": paths,
        }

    validation_timeout = int(
        ((invocation.get("tool_capability") or {}).get("validation_command") or {}).get(
            "timeout_seconds"
        )
        or common["timeout"]
    )
    postcondition_common = dict(common, timeout=validation_timeout)
    try:
        checked = command_runner.run(postcondition, **postcondition_common)
    except subprocess.TimeoutExpired as exc:
        problems = boundary_problems()
        if problems:
            return _quarantined_output_result(invocation, paths, problems)
        _write_atomic(Path(paths["postcondition_stdout"]), _redact_output(exc.stdout))
        _write_atomic(Path(paths["postcondition_stderr"]), _redact_output(exc.stderr))
        return {
            "schema_version": SCHEMA_VERSION,
            "invocation_id": invocation["invocation_id"],
            "status": "postcondition_unknown",
            "exit_code": 0,
            "replay_allowed": False,
            "completion_claim_allowed": False,
            "next_action": "rerun-postcondition-only-after-reconciliation",
            "artifact_paths": paths,
        }
    problems = boundary_problems()
    if problems:
        return _quarantined_output_result(invocation, paths, problems)
    _write_atomic(Path(paths["postcondition_stdout"]), _redact_output(checked.stdout))
    _write_atomic(Path(paths["postcondition_stderr"]), _redact_output(checked.stderr))
    return {
        "schema_version": SCHEMA_VERSION,
        "invocation_id": invocation["invocation_id"],
        "status": "verification_candidate" if int(checked.returncode) == 0 else "postcondition_failed",
        "exit_code": 0,
        "postcondition_exit_code": int(checked.returncode),
        "completion_claim_allowed": False,
        "next_action": "Verification Gate" if int(checked.returncode) == 0 else "debug-or-bounded-recovery",
        "artifact_paths": paths,
    }


def validate_invocation(payload: Mapping[str, Any], schema_path: Path | str) -> list[str]:
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    return _validate_json_instance(payload, schema, "$", schema)
