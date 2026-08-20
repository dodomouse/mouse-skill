#!/usr/bin/env python3
"""Installable Wizard-to-Diagram-Capability activation bridge.

The bridge composes existing contracts.  It does not infer or own Archify IR,
diagram rendering, task verification, or registry policy.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import math
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Mapping, Sequence


sys.dont_write_bytecode = True

ACTIVATION_SCHEMA_VERSION = "wuyong-diagram-activation/v1"
REQUEST_SCHEMA_VERSION = "wuyong-diagram-request/v1"
RESULT_SCHEMA_VERSION = "wuyong-diagram-result/v1"
TARGET_MODULE_ID = "wuyong-diagram-designer"
MAX_REQUEST_BYTES = 4 * 1024 * 1024
MAX_SCHEMA_BYTES = 1024 * 1024
MAX_CAPABILITY_BYTES = 1024 * 1024
MAX_FACADE_STDOUT_BYTES = 8 * 1024 * 1024
MAX_FACADE_STDERR_BYTES = 64 * 1024
MAX_DIAGNOSTIC_CHARS = 512
MAX_SCHEMA_DIAGNOSTICS = 8
ACTIVATION_KEYS = {"kind", "entrypoint", "input_schema", "output_schema"}

SCRIPT_ROOT = Path(__file__).resolve().parent
WIZARD_ROOT = SCRIPT_ROOT.parent
INSTALL_ROOT = WIZARD_ROOT.parent
ROUTE_ENGINE_PATH = SCRIPT_ROOT / "wuyong_route_engine.py"
LOADER_PATH = SCRIPT_ROOT / "internal_module_loader.py"
BOUNDED_RUNNER_PATH = (
    WIZARD_ROOT
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
    / "bounded_subprocess.py"
)
SAFE_FACADE_ENV_KEYS = frozenset(
    {
        "ARCHIFY_BIN",
        "ARCHIFY_CHROME",
        "ARCHIFY_NODE",
        "ARCHIFY_ROOT",
        "ARCHIFY_VERSION",
        "COMSPEC",
        "LANG",
        "NO_COLOR",
        "NPM_CONFIG_CACHE",
        "PATH",
        "PATHEXT",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONPYCACHEPREFIX",
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "WINDIR",
        "XDG_CACHE_HOME",
        "XDG_RUNTIME_DIR",
    }
)


class DiagramActivationError(ValueError):
    """Stable public activation failure with a machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _strict_json_loads(value: str) -> Any:
    def reject_constant(constant: str) -> Any:
        raise json.JSONDecodeError(
            f"non-finite numeric constant {constant!r} is not valid RFC JSON",
            value,
            0,
        )

    return json.loads(value, parse_constant=reject_constant)


def _load_module(path: Path, name: str) -> ModuleType:
    if not path.is_file():
        raise RuntimeError(f"missing installable runtime: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load installable runtime: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _route_projection(route: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "status": route.get("status"),
        "primary_route_id": route.get("primary_route_id"),
        "secondary_route_id": route.get("secondary_route_id"),
        "optional_modules": list(route.get("optional_modules") or []),
        "execution_mode": route.get("execution_mode"),
    }


def _base_result(route: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "schema_version": ACTIVATION_SCHEMA_VERSION,
        "status": "INVOCATION_FAILED",
        "error_code": None,
        "activated": False,
        "route": _route_projection(route or {}),
        "module": None,
        "facade": None,
        "diagram_result": None,
        "request_id": None,
        "result_identity": None,
        "errors": [],
    }


def _bounded_diagnostic(value: object) -> str:
    cleaned = "".join(
        character if character.isprintable() else " "
        for character in str(value).replace("\r", " ").replace("\n", " ")
    )
    return cleaned[:MAX_DIAGNOSTIC_CHARS]


def _failure(
    status: str,
    message: str,
    *,
    error_code: str | None = None,
    route: Mapping[str, Any] | None = None,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    output = result if result is not None else _base_result(route)
    output["status"] = status
    output["error_code"] = error_code or status
    output["errors"].append(_bounded_diagnostic(message))
    return output


def _read_request(path: Path) -> dict[str, Any]:
    with path.open("rb") as stream:
        data = stream.read(MAX_REQUEST_BYTES + 1)
    if len(data) > MAX_REQUEST_BYTES:
        raise ValueError(f"DiagramRequest exceeds {MAX_REQUEST_BYTES} bytes")
    value = _strict_json_loads(data.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("DiagramRequest must be a JSON object")
    return value


def _reject_nonlocal_schema_references(value: Any, location: str = "$") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            child_location = f"{location}/{key}"
            if key in {"$ref", "$dynamicRef", "$recursiveRef"}:
                if not isinstance(child, str) or not child.startswith("#"):
                    raise DiagramActivationError(
                        "SCHEMA_REFERENCE_NOT_ALLOWED",
                        f"non-local schema reference at {child_location}",
                    )
            _reject_nonlocal_schema_references(child, child_location)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _reject_nonlocal_schema_references(child, f"{location}/{index}")


def _load_schema(path: Path) -> tuple[Any, dict[str, Any]]:
    try:
        with path.open("rb") as stream:
            encoded = stream.read(MAX_SCHEMA_BYTES + 1)
    except FileNotFoundError as exc:
        raise DiagramActivationError("SCHEMA_NOT_FOUND", f"schema is missing: {path}") from exc
    except OSError as exc:
        raise DiagramActivationError("SCHEMA_NOT_FOUND", f"schema is unreadable: {exc}") from exc
    if len(encoded) > MAX_SCHEMA_BYTES:
        raise DiagramActivationError(
            "SCHEMA_TOO_LARGE",
            f"schema exceeds {MAX_SCHEMA_BYTES} bytes: {path.name}",
        )
    try:
        schema = _strict_json_loads(encoded.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise DiagramActivationError("SCHEMA_INVALID", f"schema is not valid JSON: {exc}") from exc
    if not isinstance(schema, dict):
        raise DiagramActivationError("SCHEMA_INVALID", "schema root must be an object")
    _reject_nonlocal_schema_references(schema)
    try:
        jsonschema = importlib.import_module("jsonschema")
        validator_class = jsonschema.Draft202012Validator
        validator_class.check_schema(schema)
    except ModuleNotFoundError as exc:
        raise DiagramActivationError(
            "SCHEMA_VALIDATOR_UNAVAILABLE",
            "Draft 2020-12 JSON Schema validator is unavailable",
        ) from exc
    except Exception as exc:  # jsonschema exposes version-specific SchemaError types
        raise DiagramActivationError("SCHEMA_INVALID", f"schema contract is invalid: {exc}") from exc
    return validator_class(schema), schema


def _validate_instance(
    value: Any,
    validator: Any,
    *,
    error_code: str,
    label: str,
) -> None:
    errors = sorted(
        validator.iter_errors(value),
        key=lambda item: tuple(str(part) for part in item.absolute_path),
    )
    if not errors:
        return
    summaries = []
    for error in errors[:MAX_SCHEMA_DIAGNOSTICS]:
        path = "/".join(str(part) for part in error.absolute_path) or "$"
        summaries.append(_bounded_diagnostic(f"{path}: {error.message}"))
    if len(errors) > MAX_SCHEMA_DIAGNOSTICS:
        summaries.append(f"{len(errors) - MAX_SCHEMA_DIAGNOSTICS} additional errors omitted")
    raise DiagramActivationError(error_code, f"{label} schema validation failed: {'; '.join(summaries)}")


def _facade_environment(temp_root: str | None) -> dict[str, str]:
    env = {
        str(key): str(value)
        for key, value in os.environ.items()
        if key.upper() in SAFE_FACADE_ENV_KEYS or key.upper().startswith("LC_")
    }
    if temp_root:
        resolved = Path(temp_root).expanduser().resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = str(resolved)
        env["TMP"] = str(resolved)
    return env


def _repo_file(relative: Any, field: str) -> Path:
    schema_field = field in {"input_schema", "output_schema"}
    if not isinstance(relative, str) or not relative.strip():
        if schema_field:
            raise DiagramActivationError(
                "SCHEMA_PATH_OUT_OF_SCOPE",
                f"activation.{field} must be a non-empty repository-relative path",
            )
        raise ValueError(f"activation.{field} must be a non-empty repository-relative path")
    normalized = relative.strip().replace("\\", "/")
    candidate_relative = Path(normalized)
    if candidate_relative.is_absolute() or ".." in candidate_relative.parts:
        if schema_field:
            raise DiagramActivationError(
                "SCHEMA_PATH_OUT_OF_SCOPE",
                f"activation.{field} must be a contained repository-relative path",
            )
        raise ValueError(f"activation.{field} must be a contained repository-relative path")
    candidate = (INSTALL_ROOT / candidate_relative).resolve()
    try:
        candidate.relative_to(INSTALL_ROOT.resolve())
    except ValueError as exc:
        if schema_field:
            raise DiagramActivationError(
                "SCHEMA_PATH_OUT_OF_SCOPE",
                f"activation.{field} escapes the installed skills root",
            ) from exc
        raise ValueError(f"activation.{field} escapes the installed skills root") from exc
    if not candidate.is_file():
        if schema_field:
            raise DiagramActivationError(
                "SCHEMA_NOT_FOUND",
                f"activation.{field} does not exist: {relative}",
            )
        raise ValueError(f"activation.{field} does not exist: {relative}")
    return candidate


def _parse_activation(value: Any) -> tuple[dict[str, str], dict[str, Path]]:
    if not isinstance(value, dict) or set(value) != ACTIVATION_KEYS:
        raise ValueError(f"registry activation must contain exactly {sorted(ACTIVATION_KEYS)!r}")
    if value.get("kind") != "python-cli":
        raise ValueError("registry activation kind must be python-cli")
    activation = {key: str(value[key]) for key in ACTIVATION_KEYS}
    paths = {
        field: _repo_file(activation[field], field)
        for field in ("entrypoint", "input_schema", "output_schema")
    }
    if paths["entrypoint"].suffix.casefold() != ".py":
        raise ValueError("activation.entrypoint must be a Python file")
    if paths["input_schema"].suffix.casefold() != ".json":
        raise DiagramActivationError(
            "SCHEMA_PATH_OUT_OF_SCOPE",
            "activation.input_schema must be a JSON schema file",
        )
    if paths["output_schema"].suffix.casefold() != ".json":
        raise DiagramActivationError(
            "SCHEMA_PATH_OUT_OF_SCOPE",
            "activation.output_schema must be a JSON schema file",
        )
    return activation, paths


def _module_directory(value: Any) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("registry module path must be a non-empty repository-relative path")
    normalized = value.strip().replace("\\", "/")
    relative = Path(normalized)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("registry module path must be contained in the installed skills root")
    candidate = (INSTALL_ROOT / relative).resolve()
    try:
        candidate.relative_to(INSTALL_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("registry module path escapes the installed skills root") from exc
    if not candidate.is_dir():
        raise ValueError(f"registry module path does not exist: {value}")
    return candidate


def _read_capability_facade(path: Path) -> dict[str, str]:
    try:
        with path.open("rb") as stream:
            encoded = stream.read(MAX_CAPABILITY_BYTES + 1)
        if len(encoded) > MAX_CAPABILITY_BYTES:
            raise ValueError(f"module capability exceeds {MAX_CAPABILITY_BYTES} bytes")
        payload = _strict_json_loads(encoded.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"module capability is not readable JSON: {exc}") from exc
    facade = payload.get("facade") if isinstance(payload, dict) else None
    expected_keys = {"entrypoint", "input_schema", "output_schema"}
    if not isinstance(facade, dict) or set(facade) != expected_keys:
        raise ValueError(
            f"module capability facade must contain exactly {sorted(expected_keys)!r}"
        )
    if any(not isinstance(facade[key], str) or not facade[key].strip() for key in expected_keys):
        raise ValueError("module capability facade paths must be non-empty strings")
    return {key: facade[key].strip() for key in expected_keys}


def _resolve_module(loader: ModuleType) -> tuple[dict[str, Any], dict[str, str], dict[str, Path]]:
    summary_result = loader.command_show(WIZARD_ROOT, TARGET_MODULE_ID)
    summary = summary_result.get("module") if isinstance(summary_result, dict) else None
    if (
        not isinstance(summary_result, dict)
        or summary_result.get("status") != "PASS"
        or not isinstance(summary, dict)
    ):
        raise RuntimeError(f"module registry summary failed: {summary_result!r}")
    module_root = _module_directory(summary.get("path"))
    expected_module_root = (WIZARD_ROOT / "internal-modules" / TARGET_MODULE_ID).resolve()
    if module_root != expected_module_root:
        raise RuntimeError("diagram module registry path does not identify the installed module root")
    entry_path = _repo_file(summary.get("entry"), "entry")
    if entry_path != (module_root / "MODULE.md").resolve():
        raise RuntimeError("diagram module registry entry must be the installed MODULE.md")
    capability_path = _repo_file(summary.get("capability"), "capability")
    if capability_path != (module_root / "module.capability.json").resolve():
        raise RuntimeError("diagram module capability must be the installed module.capability.json")
    activation, paths = _parse_activation(summary.get("activation"))
    capability_facade = _read_capability_facade(capability_path)
    for field, activation_path in paths.items():
        if capability_facade[field] != activation[field]:
            raise RuntimeError(
                f"registry activation.{field} does not match capability facade.{field}"
            )
        if activation_path != module_root and module_root not in activation_path.parents:
            if field in {"input_schema", "output_schema"}:
                raise DiagramActivationError(
                    "SCHEMA_PATH_OUT_OF_SCOPE",
                    f"registry activation.{field} is outside the diagram module",
                )
            raise RuntimeError(f"registry activation.{field} is outside the diagram module")

    # Only resolve/read MODULE.md after every Registry-controlled path has
    # passed containment and capability-alignment checks.
    resolution = loader.command_resolve(WIZARD_ROOT, TARGET_MODULE_ID)
    if resolution.get("status") != "PASS":
        raise RuntimeError(f"module resolution failed: {resolution!r}")
    records = [
        record
        for record in resolution.get("records", [])
        if isinstance(record, dict) and record.get("module_id") == TARGET_MODULE_ID
    ]
    if len(records) != 1:
        raise RuntimeError("module resolution did not return exactly one diagram capability")
    record = records[0]
    resolved_entry = record.get("entry_path")
    if not isinstance(resolved_entry, str) or Path(resolved_entry).resolve() != entry_path:
        raise RuntimeError("resolved diagram MODULE.md does not match the validated registry entry")
    if record.get("activation") != summary.get("activation"):
        raise RuntimeError("resolved diagram activation differs from the validated registry summary")
    return record, activation, paths


def _facade_argv(
    entrypoint: Path,
    request_path: Path,
    *,
    diagram_result_path: Path | None,
    archify_bin: str | None,
    archify_root: str | None,
    archify_version: str | None,
    node_executable: str | None,
    temp_root: str | None,
    cwd: str | None,
    timeout_seconds: float,
) -> list[str]:
    argv = [
        sys.executable,
        str(entrypoint),
        "--request",
        str(request_path),
        "--timeout-seconds",
        str(timeout_seconds),
    ]
    for flag, value in (
        ("--result", str(diagram_result_path) if diagram_result_path is not None else None),
        ("--archify-bin", archify_bin),
        ("--archify-root", archify_root),
        ("--archify-version", archify_version),
        ("--node-executable", node_executable),
        ("--temp-root", temp_root),
        ("--cwd", cwd),
    ):
        if value:
            argv.extend((flag, value))
    return argv


def activate_diagram(
    *,
    user_text: str = "",
    task_intent: str | None = None,
    diagram_request_path: str | Path | None = None,
    diagram_result_path: str | Path | None = None,
    archify_bin: str | None = None,
    archify_root: str | None = None,
    archify_version: str | None = None,
    node_executable: str | None = None,
    temp_root: str | None = None,
    cwd: str | None = None,
    timeout_seconds: float = 120.0,
) -> dict[str, Any]:
    """Route one public Wizard instruction and invoke the registered facade."""

    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        return _failure("INVALID_REQUEST", "timeout_seconds must be finite and positive")
    try:
        route_engine = _load_module(ROUTE_ENGINE_PATH, "wuyong_packaged_route_engine")
        # The canonical route engine is byte-projected into the installed skill.
        # Normalize its repository-relative policy pointer for this installed layout.
        route_engine.INDEPENDENT_REVIEW_POLICY_PATH = (
            WIZARD_ROOT
            / "internal-modules"
            / "wuyong-verification-gate"
            / "templates"
            / "independent-review-policy.json"
        )
        route = route_engine.decide_route(user_text=user_text, task_intent=task_intent)
    except Exception as exc:  # noqa: BLE001
        return _failure("ROUTE_FAILED", f"diagram route evaluation failed: {exc}")
    if not isinstance(route, dict):
        return _failure("ROUTE_FAILED", "diagram route evaluation returned a non-object")

    result = _base_result(route)
    optional_modules = route.get("optional_modules")
    if not isinstance(optional_modules, list) or any(
        not isinstance(module_id, str) for module_id in optional_modules
    ):
        return _failure("ROUTE_FAILED", "route optional_modules is malformed", result=result)
    if TARGET_MODULE_ID not in optional_modules:
        result.update(status="NOT_ACTIVATED", activated=False)
        return result

    try:
        loader = _load_module(LOADER_PATH, "wuyong_packaged_internal_module_loader")
        record, activation, activation_paths = _resolve_module(loader)
    except DiagramActivationError as exc:
        return _failure(
            "MODULE_RESOLUTION_FAILED",
            str(exc),
            error_code=exc.code,
            result=result,
        )
    except Exception as exc:  # noqa: BLE001
        return _failure("MODULE_RESOLUTION_FAILED", str(exc), result=result)

    result["activated"] = True
    result["module"] = {
        "module_id": TARGET_MODULE_ID,
        "entry_path": record.get("entry_path"),
        "load_reason": f"route.optional_modules:{TARGET_MODULE_ID}",
        "loader_load_reason": record.get("load_reason"),
        "activation": activation,
    }

    if diagram_request_path is None:
        return _failure(
            "INVALID_REQUEST",
            "diagram intent requires an explicit DiagramRequest v1 path",
            error_code="INVALID_DIAGRAM_REQUEST",
            result=result,
        )
    request_path = Path(diagram_request_path).expanduser().resolve()
    try:
        request = _read_request(request_path)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        return _failure(
            "INVALID_REQUEST",
            f"could not read DiagramRequest: {exc}",
            error_code="INVALID_DIAGRAM_REQUEST",
            result=result,
        )
    try:
        input_validator, _ = _load_schema(activation_paths["input_schema"])
        output_validator, _ = _load_schema(activation_paths["output_schema"])
        _validate_instance(
            request,
            input_validator,
            error_code="INVALID_DIAGRAM_REQUEST",
            label="DiagramRequest",
        )
    except DiagramActivationError as exc:
        return _failure(
            "INVALID_REQUEST",
            str(exc),
            error_code=exc.code,
            result=result,
        )
    request_id = request["request_id"]
    result["request_id"] = request_id
    output_path = Path(diagram_result_path).expanduser().resolve() if diagram_result_path else None
    if output_path is not None:
        protected_paths = {
            request_path,
            activation_paths["entrypoint"],
            activation_paths["input_schema"],
            activation_paths["output_schema"],
        }
        if any(os.path.normcase(str(output_path)) == os.path.normcase(str(path)) for path in protected_paths):
            return _failure(
                "INVALID_REQUEST",
                "DiagramResult path aliases a protected activation input",
                error_code="INVALID_DIAGRAM_REQUEST",
                result=result,
            )
    argv = _facade_argv(
        activation_paths["entrypoint"],
        request_path,
        diagram_result_path=output_path,
        archify_bin=archify_bin,
        archify_root=archify_root,
        archify_version=archify_version,
        node_executable=node_executable,
        temp_root=temp_root,
        cwd=cwd,
        timeout_seconds=timeout_seconds,
    )
    process_cwd = Path(cwd).expanduser().resolve() if cwd else Path.cwd()
    try:
        bounded_runner = _load_module(BOUNDED_RUNNER_PATH, "wuyong_diagram_bounded_subprocess")
        completed = bounded_runner.run_bounded_streams(
            argv,
            cwd=process_cwd,
            env=_facade_environment(temp_root),
            timeout_seconds=timeout_seconds * 4 + 30,
            max_stdout_bytes=MAX_FACADE_STDOUT_BYTES,
            max_stderr_bytes=MAX_FACADE_STDERR_BYTES,
        )
    except (OSError, RuntimeError) as exc:
        return _failure(
            "INVOCATION_FAILED",
            f"could not safely run diagram facade: {exc}",
            error_code="FACADE_INVOCATION_FAILED",
            result=result,
        )

    stderr = _bounded_diagnostic(completed.stderr.decode("utf-8", errors="replace"))
    result["facade"] = {
        "kind": "python-cli",
        "entrypoint": activation["entrypoint"],
        "exit_code": completed.returncode,
        "timed_out": completed.timed_out,
        "termination_reason": completed.termination_reason,
        "stdout_sha256": completed.stdout_sha256,
        "stderr_sha256": completed.stderr_sha256,
        "stdout_bytes": completed.stdout_bytes,
        "stderr_bytes": completed.stderr_bytes,
        "stdout_truncated": completed.stdout_truncated,
        "stderr_truncated": completed.stderr_truncated,
        "stderr_summary": stderr,
    }
    if completed.timed_out:
        return _failure(
            "INVOCATION_FAILED",
            "diagram facade timed out and its process tree was terminated",
            error_code="FACADE_TIMEOUT",
            result=result,
        )
    if completed.stdout_truncated or completed.stderr_truncated:
        return _failure(
            "INVOCATION_FAILED",
            f"diagram facade output exceeded its bounded capture limit ({completed.termination_reason})",
            error_code="FACADE_OUTPUT_LIMIT_EXCEEDED",
            result=result,
        )
    if completed.termination_reason != "completed":
        return _failure(
            "INVOCATION_FAILED",
            "diagram facade did not finish with a completed process boundary",
            error_code="FACADE_INVOCATION_FAILED",
            result=result,
        )
    try:
        stdout = completed.stdout.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return _failure(
            "INVOCATION_FAILED",
            "diagram facade stdout is not valid UTF-8",
            error_code="INVALID_DIAGRAM_RESULT",
            result=result,
        )
    try:
        diagram_result = _strict_json_loads(stdout)
    except json.JSONDecodeError as exc:
        return _failure(
            "INVOCATION_FAILED",
            f"diagram facade stdout is not JSON: {exc}",
            error_code="INVALID_DIAGRAM_RESULT",
            result=result,
        )
    if not isinstance(diagram_result, dict):
        return _failure(
            "INVOCATION_FAILED",
            "diagram facade result must be an object",
            error_code="INVALID_DIAGRAM_RESULT",
            result=result,
        )
    if diagram_result.get("schema_version") != RESULT_SCHEMA_VERSION:
        return _failure(
            "INVOCATION_FAILED",
            "diagram facade result schema_version is invalid",
            error_code="INVALID_DIAGRAM_RESULT",
            result=result,
        )
    if diagram_result.get("request_id") != request_id:
        return _failure(
            "INVOCATION_FAILED",
            "diagram facade result request_id mismatch",
            error_code="INVALID_DIAGRAM_RESULT",
            result=result,
        )
    try:
        _validate_instance(
            diagram_result,
            output_validator,
            error_code="INVALID_DIAGRAM_RESULT",
            label="DiagramResult",
        )
    except DiagramActivationError as exc:
        return _failure(
            "INVOCATION_FAILED",
            str(exc),
            error_code=exc.code,
            result=result,
        )
    result["diagram_result"] = diagram_result
    canonical_result = _stable_json(diagram_result).encode("utf-8")
    result_sha256 = hashlib.sha256(canonical_result).hexdigest()
    result["result_identity"] = {
        "id": f"sha256:{result_sha256}",
        "bytes": len(canonical_result),
        "sha256": result_sha256,
    }
    if output_path is not None:
        try:
            with output_path.open("rb") as stream:
                saved_result = stream.read(MAX_FACADE_STDOUT_BYTES + 1)
        except OSError as exc:
            return _failure(
                "INVOCATION_FAILED",
                f"DiagramResult file is unavailable: {exc}",
                error_code="INVALID_DIAGRAM_RESULT",
                result=result,
            )
        if len(saved_result) > MAX_FACADE_STDOUT_BYTES:
            return _failure(
                "INVOCATION_FAILED",
                "DiagramResult file exceeds the bounded result limit",
                error_code="INVALID_DIAGRAM_RESULT",
                result=result,
            )
        try:
            saved_payload = _strict_json_loads(saved_result.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            return _failure(
                "INVOCATION_FAILED",
                f"DiagramResult file is invalid JSON: {exc}",
                error_code="INVALID_DIAGRAM_RESULT",
                result=result,
            )
        if saved_payload != diagram_result:
            return _failure(
                "INVOCATION_FAILED",
                "DiagramResult file differs from facade stdout",
                error_code="INVALID_DIAGRAM_RESULT",
                result=result,
            )
    adapter_success = diagram_result.get("adapter_status") == "SUCCESS"
    if completed.returncode != 0 or not adapter_success:
        return _failure(
            "FACADE_FAILED",
            f"diagram facade failed closed: exit={completed.returncode}, "
            f"adapter_status={diagram_result.get('adapter_status')!r}",
            error_code="FACADE_FAILED",
            result=result,
        )
    result.update(status="SUCCESS", error_code=None)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-text", default="")
    parser.add_argument("--task-intent")
    parser.add_argument("--diagram-request", dest="diagram_request_path")
    parser.add_argument("--diagram-result", dest="diagram_result_path")
    parser.add_argument("--archify-bin")
    parser.add_argument("--archify-root")
    parser.add_argument("--archify-version")
    parser.add_argument("--node-executable")
    parser.add_argument("--temp-root")
    parser.add_argument("--cwd")
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    args = parser.parse_args(argv)
    result = activate_diagram(**vars(args))
    print(_stable_json(result), end="")
    return 0 if result["status"] in {"SUCCESS", "NOT_ACTIVATED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
