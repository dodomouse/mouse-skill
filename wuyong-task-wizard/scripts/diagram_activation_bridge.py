#!/usr/bin/env python3
"""Installable Wizard-to-Diagram-Capability activation bridge.

The bridge composes existing contracts.  It does not infer or own Archify IR,
diagram rendering, task verification, or registry policy.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import subprocess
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
MAX_CAPTURE_CHARS = 16 * 1024 * 1024
ACTIVATION_KEYS = {"kind", "entrypoint", "input_schema", "output_schema"}

SCRIPT_ROOT = Path(__file__).resolve().parent
WIZARD_ROOT = SCRIPT_ROOT.parent
INSTALL_ROOT = WIZARD_ROOT.parent
ROUTE_ENGINE_PATH = SCRIPT_ROOT / "wuyong_route_engine.py"
LOADER_PATH = SCRIPT_ROOT / "internal_module_loader.py"


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _load_module(path: Path, name: str) -> ModuleType:
    if not path.is_file():
        raise RuntimeError(f"missing installable runtime: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load installable runtime: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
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
        "activated": False,
        "route": _route_projection(route or {}),
        "module": None,
        "facade": None,
        "diagram_result": None,
        "errors": [],
    }


def _failure(
    status: str,
    message: str,
    *,
    route: Mapping[str, Any] | None = None,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    output = result if result is not None else _base_result(route)
    output["status"] = status
    output["errors"].append(message)
    return output


def _read_request(path: Path) -> dict[str, Any]:
    with path.open("rb") as stream:
        data = stream.read(MAX_REQUEST_BYTES + 1)
    if len(data) > MAX_REQUEST_BYTES:
        raise ValueError(f"DiagramRequest exceeds {MAX_REQUEST_BYTES} bytes")
    value = json.loads(data.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("DiagramRequest must be a JSON object")
    if value.get("schema_version") != REQUEST_SCHEMA_VERSION:
        raise ValueError(f"DiagramRequest schema_version must be {REQUEST_SCHEMA_VERSION}")
    request_id = value.get("request_id")
    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError("DiagramRequest request_id must be a non-empty string")
    return value


def _repo_file(relative: Any, field: str) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError(f"activation.{field} must be a non-empty repository-relative path")
    normalized = relative.strip().replace("\\", "/")
    candidate_relative = Path(normalized)
    if candidate_relative.is_absolute() or ".." in candidate_relative.parts:
        raise ValueError(f"activation.{field} must be a contained repository-relative path")
    candidate = (INSTALL_ROOT / candidate_relative).resolve()
    try:
        candidate.relative_to(INSTALL_ROOT.resolve())
    except ValueError as exc:
        raise ValueError(f"activation.{field} escapes the installed skills root") from exc
    if not candidate.is_file():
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
        raise ValueError("activation.input_schema must be a JSON schema file")
    if paths["output_schema"].suffix.casefold() != ".json":
        raise ValueError("activation.output_schema must be a JSON schema file")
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
        payload = json.loads(path.read_text(encoding="utf-8"))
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
            result=result,
        )
    request_path = Path(diagram_request_path).expanduser().resolve()
    try:
        request = _read_request(request_path)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        return _failure("INVALID_REQUEST", f"could not read DiagramRequest: {exc}", result=result)
    output_path = Path(diagram_result_path).expanduser().resolve() if diagram_result_path else None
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
        completed = subprocess.run(
            argv,
            cwd=str(process_cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds * 4 + 30,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return _failure("INVOCATION_FAILED", "diagram facade timed out", result=result)
    except OSError as exc:
        return _failure("INVOCATION_FAILED", f"could not launch diagram facade: {exc}", result=result)

    stdout = completed.stdout
    stderr = completed.stderr
    if len(stdout) > MAX_CAPTURE_CHARS or len(stderr) > MAX_CAPTURE_CHARS:
        return _failure("INVOCATION_FAILED", "diagram facade output exceeded capture limit", result=result)
    result["facade"] = {
        "kind": "python-cli",
        "entrypoint": activation["entrypoint"],
        "exit_code": completed.returncode,
        "stderr": stderr[-4096:],
    }
    try:
        diagram_result = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return _failure("INVOCATION_FAILED", f"diagram facade stdout is not JSON: {exc}", result=result)
    if not isinstance(diagram_result, dict):
        return _failure("INVOCATION_FAILED", "diagram facade result must be an object", result=result)
    result["diagram_result"] = diagram_result
    if diagram_result.get("schema_version") != RESULT_SCHEMA_VERSION:
        return _failure("INVOCATION_FAILED", "diagram facade result schema_version is invalid", result=result)
    if diagram_result.get("request_id") != request.get("request_id"):
        return _failure("INVOCATION_FAILED", "diagram facade result request_id mismatch", result=result)
    adapter_success = diagram_result.get("adapter_status") == "SUCCESS"
    if completed.returncode != 0 or not adapter_success:
        return _failure(
            "FACADE_FAILED",
            f"diagram facade failed closed: exit={completed.returncode}, "
            f"adapter_status={diagram_result.get('adapter_status')!r}",
            result=result,
        )
    result["status"] = "SUCCESS"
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
