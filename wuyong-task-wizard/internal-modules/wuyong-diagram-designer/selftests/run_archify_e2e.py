#!/usr/bin/env python3
"""Opt-in real-Archify E2E for the MouseSkill Diagram Capability.

The hermetic unit suite does not invoke an external engine or browser.  This
runner intentionally does: it creates minimal architecture and workflow Typed
IR, sends DiagramRequest v1 documents through the facade CLI, and records
DiagramResult, receipt, artifact, sidecar, and independent SHA-256 evidence.

Archify remains an independent installation.  The runner neither imports nor
modifies its source.  On Windows, callers must put temporary and output roots
on a non-C drive; the same options work with ordinary paths on POSIX.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from typing import Any, Mapping, Sequence


RUNNER = Path(__file__).resolve()
MODULE_ROOT = RUNNER.parents[1]
FACADE = MODULE_ROOT / "scripts" / "diagram_capability.py"
RESULT_SCHEMA = MODULE_ROOT / "templates" / "diagram-result.schema.json"
REQUEST_SCHEMA_VERSION = "wuyong-diagram-request/v1"
EVIDENCE_SCHEMA_VERSION = "wuyong-archify-e2e-evidence/v1"
MAX_JSON_BYTES = 16 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


MINIMAL_TYPED_IR: dict[str, dict[str, Any]] = {
    "architecture": {
        "schema_version": 1,
        "diagram_type": "architecture",
        "meta": {
            "title": "MouseSkill Archify E2E Architecture",
            "quality_profile": "standard",
            "viewBox": [900, 460],
        },
        "components": [
            {"id": "client", "type": "external", "label": "Client", "pos": [70, 180], "size": [140, 72]},
            {"id": "api", "type": "backend", "label": "API", "pos": [350, 180], "size": [140, 72]},
            {"id": "store", "type": "database", "label": "Store", "pos": [630, 180], "size": [140, 72]},
        ],
        "connections": [
            {"id": "request", "from": "client", "to": "api", "label": "HTTPS"},
            {"id": "persist", "from": "api", "to": "store", "label": "write"},
        ],
    },
    "workflow": {
        "schema_version": 1,
        "diagram_type": "workflow",
        "meta": {
            "title": "MouseSkill Archify E2E Workflow",
            "quality_profile": "standard",
            "viewBox": [900, 420],
        },
        "lanes": [{"id": "delivery", "label": "Delivery"}],
        "mainPath": ["request", "process", "complete"],
        "nodes": [
            {"id": "request", "lane": "delivery", "col": 0, "type": "frontend", "label": "Request"},
            {"id": "process", "lane": "delivery", "col": 2, "type": "backend", "label": "Process"},
            {"id": "complete", "lane": "delivery", "col": 4, "type": "external", "label": "Complete"},
        ],
        "edges": [
            {"id": "request-process", "from": "request", "to": "process"},
            {"id": "process-complete", "from": "process", "to": "complete"},
        ],
    },
}


class RunnerError(RuntimeError):
    """Environment or contract error that prevents an evidence-bearing run."""


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _file_identity(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
    return {"path": str(path.resolve()), "bytes": size, "sha256": digest.hexdigest()}


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(_stable_json(value))


def _read_json(path: Path, label: str) -> Any:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise RunnerError(f"{label} is unavailable: {exc}") from exc
    if size > MAX_JSON_BYTES:
        raise RunnerError(f"{label} exceeds the {MAX_JSON_BYTES}-byte evidence limit")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise RunnerError(f"{label} is not readable JSON: {exc}") from exc


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _storage_path(path: Path, label: str) -> Path:
    resolved = path.expanduser().resolve()
    if os.name == "nt" and resolved.drive.casefold() == "c:":
        raise RunnerError(f"{label} must not write under C:\\; configure a non-C-drive path")
    return resolved


def _positive_timeout(value: str | float) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("timeout must be a positive finite number") from exc
    if not math.isfinite(numeric) or numeric <= 0:
        raise argparse.ArgumentTypeError("timeout must be a positive finite number")
    return numeric


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    return value if value and value.strip() else None


def _default_run_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"archify-e2e-{timestamp}-{os.getpid()}"


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run architecture/workflow Diagram Capability E2E against independent Archify"
    )
    parser.add_argument("--archify-root", default=_env("ARCHIFY_ROOT"))
    parser.add_argument("--archify-bin", default=_env("ARCHIFY_BIN"))
    parser.add_argument("--archify-version", default=_env("ARCHIFY_VERSION"))
    parser.add_argument("--node-executable", default=_env("ARCHIFY_NODE"))
    parser.add_argument("--chrome", default=_env("ARCHIFY_CHROME"))
    parser.add_argument(
        "--temp-root",
        default=_env("ARCHIFY_E2E_TEMP_ROOT"),
        required=_env("ARCHIFY_E2E_TEMP_ROOT") is None,
        help="Dedicated temporary root; on Windows this must not be on C:",
    )
    parser.add_argument(
        "--output-root",
        default=_env("ARCHIFY_E2E_OUTPUT_ROOT"),
        required=_env("ARCHIFY_E2E_OUTPUT_ROOT") is None,
        help="Evidence/artifact root; on Windows this must not be on C:",
    )
    parser.add_argument("--run-id", help="Optional safe child-directory name")
    parser.add_argument("--quality", choices=("standard", "showcase"), default="standard")
    parser.add_argument("--timeout-seconds", type=_positive_timeout, default=180.0)
    args = parser.parse_args(argv)
    args.run_id = args.run_id or _default_run_id()
    if RUN_ID_RE.fullmatch(args.run_id) is None:
        parser.error("--run-id must use letters, digits, dot, underscore, or hyphen (maximum 80 characters)")
    return args


def _load_result_validator() -> tuple[Any, Mapping[str, Any]]:
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise RunnerError("the opt-in E2E runner requires the Python 'jsonschema' package") from exc
    schema = _read_json(RESULT_SCHEMA, "DiagramResult schema")
    if not isinstance(schema, dict):
        raise RunnerError("DiagramResult schema must be a JSON object")
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:  # jsonschema exposes version-specific subclasses
        raise RunnerError(f"DiagramResult schema is invalid: {exc}") from exc
    return Draft202012Validator(schema), schema


def _schema_errors(validator: Any, value: Any) -> list[str]:
    rendered: list[str] = []
    for error in sorted(validator.iter_errors(value), key=lambda item: list(item.absolute_path)):
        location = "$"
        for part in error.absolute_path:
            location += f"[{part}]" if isinstance(part, int) else f".{part}"
        rendered.append(f"{location}: {error.message}")
    return rendered


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


def _sequence(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _check(checks: list[dict[str, Any]], errors: list[str], check_id: str, condition: bool, detail: str) -> None:
    check: dict[str, Any] = {"id": check_id, "status": "pass" if condition else "fail"}
    if not condition:
        check["detail"] = detail
        errors.append(f"{check_id}: {detail}")
    checks.append(check)


def _verify_phases(
    result: Mapping[str, Any], checks: list[dict[str, Any]], errors: list[str]
) -> dict[str, Mapping[str, Any]]:
    evidence = _mapping(result.get("engine_evidence"))
    operational = [
        phase
        for phase in _sequence(evidence.get("phases"))
        if isinstance(phase, dict) and phase.get("phase") in {"validate", "deliver", "visual-check"}
    ]
    names = [str(phase.get("phase")) for phase in operational]
    expected = ["validate", "deliver", "visual-check"]
    _check(checks, errors, "phase.order", names == expected, f"expected {expected}, got {names}")
    phases = {str(phase.get("phase")): phase for phase in operational}
    for name in expected:
        phase = phases.get(name, {})
        receipt = _mapping(phase.get("receipt"))
        stdout_sha256 = phase.get("stdout_sha256")
        phase_ok = (
            phase.get("status") == "pass"
            and phase.get("returncode") == 0
            and phase.get("timed_out") is False
            and phase.get("stdout_truncated") is False
            and phase.get("launch_error") is None
            and isinstance(stdout_sha256, str)
            and SHA256_RE.fullmatch(stdout_sha256) is not None
            and receipt.get("parse_status") == "valid"
            and receipt.get("schema_version") == 1
            and receipt.get("ok") is True
            and receipt.get("command") == name
            and receipt.get("sha256") == stdout_sha256
            and isinstance(receipt.get("raw"), dict)
        )
        _check(checks, errors, f"phase.{name}.receipt", phase_ok, f"{name} phase is not a passing bound receipt")
    return phases


def _declared_path(value: Any, artifact_dir: Path) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = Path(value)
    return candidate.resolve() if candidate.is_absolute() else (artifact_dir / candidate).resolve()


def _verify_artifacts(
    result: Mapping[str, Any],
    artifact_path: Path,
    artifact_dir: Path,
    phases: Mapping[str, Mapping[str, Any]],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> list[dict[str, Any]]:
    evidence = _mapping(result.get("engine_evidence"))
    artifacts = [item for item in _sequence(evidence.get("artifacts")) if isinstance(item, dict)]
    recomputed: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()
    roles: dict[str, Mapping[str, Any]] = {}
    for index, item in enumerate(artifacts):
        value = item.get("path")
        if not isinstance(value, str) or not value:
            _check(checks, errors, f"artifact.{index}.path", False, "artifact evidence has no path")
            continue
        path = Path(value).resolve()
        role = str(item.get("role") or "")
        roles.setdefault(role, item)
        _check(checks, errors, f"artifact.{index}.exists", path.is_file(), f"artifact is missing: {path}")
        _check(
            checks,
            errors,
            f"artifact.{index}.contained",
            _is_within(path, artifact_dir),
            f"artifact escapes isolated artifact directory: {path}",
        )
        _check(
            checks,
            errors,
            f"artifact.{index}.unique",
            path not in seen_paths,
            f"duplicate artifact path: {path}",
        )
        seen_paths.add(path)
        if not path.is_file():
            continue
        identity = _file_identity(path)
        identity.update({"role": role, "source_phase": item.get("source_phase")})
        recomputed.append(identity)
        matches = identity["bytes"] == item.get("bytes") and identity["sha256"] == item.get("sha256")
        _check(checks, errors, f"artifact.{index}.identity", matches, f"recorded identity does not match {path}")

    diagram = roles.get("diagram_html", {})
    diagram_ok = (
        Path(str(diagram.get("path", ""))).resolve() == artifact_path.resolve()
        and diagram.get("source_phase") == "deliver"
        and diagram.get("receipt_digest_match") is True
    )
    _check(checks, errors, "artifact.diagram_html", diagram_ok, "delivery HTML is not receipt-bound to the requested path")
    deliver_raw = _mapping(_mapping(phases.get("deliver", {}).get("receipt")).get("raw"))
    delivered_identity = _mapping(deliver_raw.get("artifact"))
    delivery_binding = (
        diagram_ok
        and Path(str(deliver_raw.get("output", ""))).resolve() == artifact_path.resolve()
        and delivered_identity.get("bytes") == diagram.get("bytes")
        and delivered_identity.get("sha256") == diagram.get("sha256")
    )
    _check(
        checks,
        errors,
        "artifact.delivery_receipt_binding",
        delivery_binding,
        "deliver receipt does not bind the requested HTML bytes and digest",
    )

    visual_receipt_artifact = roles.get("visual_receipt", {})
    visual_receipt_ok = (
        visual_receipt_artifact.get("source_phase") == "visual-check"
        and visual_receipt_artifact.get("receipt_digest_match") is True
        and isinstance(visual_receipt_artifact.get("path"), str)
    )
    _check(
        checks,
        errors,
        "artifact.visual_receipt",
        visual_receipt_ok,
        "visual receipt sidecar is missing or unbound",
    )
    _check(
        checks,
        errors,
        "artifact.visual_contact_sheet",
        "visual_contactSheet" in roles,
        "visual contact-sheet evidence is missing",
    )
    screenshot_roles = sorted(role for role in roles if role.startswith("visual_screenshot_"))
    _check(checks, errors, "artifact.visual_screenshots", bool(screenshot_roles), "visual screenshot evidence is missing")

    visual_phase = phases.get("visual-check", {})
    visual_raw = _mapping(_mapping(visual_phase.get("receipt")).get("raw"))
    captures = _mapping(visual_raw.get("captures"))
    sidecars = _mapping(visual_raw.get("sidecars"))
    visual_shape = (
        visual_raw.get("status") == "pass"
        and visual_raw.get("visualReview") == "pending"
        and _mapping(visual_raw.get("artifact")).get("bytes") == diagram.get("bytes")
        and _mapping(visual_raw.get("artifact")).get("sha256") == diagram.get("sha256")
        and _mapping(visual_raw.get("containment")).get("status") == "pass"
        and captures.get("status") == "pass"
        and isinstance(captures.get("screenshots"), list)
        and bool(captures.get("screenshots"))
        and isinstance(sidecars.get("receipt"), str)
        and isinstance(sidecars.get("contactSheet"), str)
        and captures.get("contactSheet") == sidecars.get("contactSheet")
    )
    _check(checks, errors, "artifact.visual_receipt_shape", visual_shape, "visual receipt is incomplete")
    screenshot_entries = _sequence(captures.get("screenshots"))
    screenshot_shape = bool(screenshot_entries) and all(
        isinstance(item, dict)
        and isinstance(item.get("file"), str)
        and bool(item.get("file"))
        and item.get("ok") is True
        and item.get("overflowX") is False
        and item.get("overflowY") is False
        for item in screenshot_entries
    )
    _check(
        checks,
        errors,
        "artifact.visual_screenshot_receipts",
        screenshot_shape and len(screenshot_entries) == len(screenshot_roles),
        "visual screenshot receipt entries are incomplete or do not match artifact evidence",
    )
    receipt_declared = _declared_path(sidecars.get("receipt"), artifact_path.parent)
    contact_declared = _declared_path(sidecars.get("contactSheet"), artifact_path.parent)
    sidecar_paths = (
        receipt_declared is not None
        and contact_declared is not None
        and receipt_declared == Path(str(visual_receipt_artifact.get("path", ""))).resolve()
        and contact_declared == Path(str(roles.get("visual_contactSheet", {}).get("path", ""))).resolve()
    )
    _check(
        checks,
        errors,
        "artifact.visual_sidecar_paths",
        sidecar_paths,
        "visual receipt-declared sidecars do not match normalized artifact evidence",
    )
    if visual_receipt_ok:
        receipt_path = Path(str(visual_receipt_artifact["path"])).resolve()
        try:
            receipt_sidecar = _read_json(receipt_path, "visual-check receipt sidecar")
        except RunnerError as exc:
            checks.append({"id": "artifact.visual_receipt_content", "status": "fail", "detail": str(exc)})
            errors.append(f"artifact.visual_receipt_content: {exc}")
        else:
            _check(
                checks,
                errors,
                "artifact.visual_receipt_content",
                receipt_sidecar == visual_raw,
                "visual receipt sidecar differs from normalized raw receipt",
            )
            _check(
                checks,
                errors,
                "artifact.visual_receipt_stdout_sha",
                visual_receipt_artifact.get("sha256") == visual_phase.get("stdout_sha256"),
                "visual receipt sidecar digest does not bind raw CLI stdout",
            )
    return recomputed


def _request(diagram_type: str, source: Path, artifact: Path, quality: str) -> dict[str, Any]:
    return {
        "schema_version": REQUEST_SCHEMA_VERSION,
        "request_id": f"archify-e2e-{diagram_type}",
        "operation": "deliver",
        "diagram_type": diagram_type,
        "source": {"format": "archify_typed_ir", "path": str(source.resolve())},
        "output": {
            "artifact_path": str(artifact.resolve()),
            "quality": quality,
            "visual_check": "required",
        },
        "backend_policy": {
            "mode": "archify_required",
            "legacy_fallback": "deny",
            "semantic_loss": "reject",
        },
    }


def _facade_argv(
    args: argparse.Namespace, request: Path, result: Path, temp_root: Path, cwd: Path
) -> list[str]:
    argv = [
        sys.executable,
        str(FACADE),
        "--request",
        str(request),
        "--result",
        str(result),
        "--temp-root",
        str(temp_root),
        "--cwd",
        str(cwd),
        "--timeout-seconds",
        str(args.timeout_seconds),
    ]
    for flag, value in (
        ("--archify-bin", args.archify_bin),
        ("--archify-root", args.archify_root),
        ("--archify-version", args.archify_version),
        ("--node-executable", args.node_executable),
    ):
        if value:
            argv.extend((flag, str(value)))
    return argv


def _child_environment(temp_root: Path, chrome: str | None) -> dict[str, str]:
    environment = dict(os.environ)
    environment.update(
        {
            "TEMP": str(temp_root),
            "TMP": str(temp_root),
            "TMPDIR": str(temp_root),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPYCACHEPREFIX": str(temp_root / "pycache"),
            "PYTHONIOENCODING": "utf-8",
            "NPM_CONFIG_CACHE": str(temp_root / "npm-cache"),
            "XDG_CACHE_HOME": str(temp_root / "xdg-cache"),
        }
    )
    if chrome:
        environment["ARCHIFY_CHROME"] = chrome
    return environment


def _run_case(
    diagram_type: str,
    args: argparse.Namespace,
    run_dir: Path,
    run_temp: Path,
    validator: Any,
) -> dict[str, Any]:
    case_dir = run_dir / diagram_type
    case_temp = run_temp / diagram_type
    case_dir.mkdir(parents=True, exist_ok=False)
    case_temp.mkdir(parents=True, exist_ok=False)
    input_dir = case_dir / "inputs"
    result_dir = case_dir / "results"
    artifact_dir = case_dir / "artifacts"
    input_dir.mkdir(exist_ok=False)
    result_dir.mkdir(exist_ok=False)
    artifact_dir.mkdir(exist_ok=False)
    source_path = input_dir / f"{diagram_type}.json"
    artifact_path = artifact_dir / f"{diagram_type}.html"
    request_path = input_dir / "diagram-request.json"
    result_path = result_dir / "diagram-result.json"
    typed_ir = json.loads(json.dumps(MINIMAL_TYPED_IR[diagram_type]))
    typed_ir["meta"]["quality_profile"] = args.quality
    request = _request(diagram_type, source_path, artifact_path, args.quality)
    _write_json(source_path, typed_ir)
    _write_json(request_path, request)
    source_before = _file_identity(source_path)
    command = _facade_argv(args, request_path, result_path, case_temp, case_dir)
    started = datetime.now(timezone.utc).isoformat()
    outer_timeout = args.timeout_seconds * 4 + 30
    try:
        completed = subprocess.run(
            command,
            cwd=str(case_dir),
            env=_child_environment(case_temp, args.chrome),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=outer_timeout,
            check=False,
            shell=False,
        )
        exit_code: int | None = completed.returncode
        stdout = completed.stdout
        stderr = completed.stderr
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        exit_code = None
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else str(exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else str(exc.stderr or "")
        timed_out = True

    checks: list[dict[str, Any]] = []
    errors: list[str] = []
    _check(checks, errors, "process.timeout", not timed_out, f"facade exceeded {outer_timeout} seconds")
    _check(checks, errors, "process.exit_code", exit_code == 0, f"facade exit code was {exit_code}")
    source_after = _file_identity(source_path) if source_path.is_file() else None
    _check(checks, errors, "source.immutable", source_after == source_before, "facade or Archify changed the Typed IR source")

    stdout_result: Any = None
    try:
        stdout_result = json.loads(stdout)
    except (TypeError, ValueError) as exc:
        checks.append({"id": "process.stdout_json", "status": "fail", "detail": str(exc)})
        errors.append(f"process.stdout_json: {exc}")
    else:
        _check(checks, errors, "process.stdout_json", isinstance(stdout_result, dict), "facade stdout is not a JSON object")

    result_value: Any = None
    if result_path.is_file():
        try:
            result_value = _read_json(result_path, "DiagramResult")
        except RunnerError as exc:
            checks.append({"id": "result.read", "status": "fail", "detail": str(exc)})
            errors.append(f"result.read: {exc}")
    else:
        checks.append({"id": "result.read", "status": "fail", "detail": "DiagramResult is missing"})
        errors.append("result.read: DiagramResult is missing")
    if result_value is not None:
        _check(checks, errors, "result.stdout_match", result_value == stdout_result, "stdout and --result JSON differ")
        schema_errors = _schema_errors(validator, result_value)
        _check(
            checks,
            errors,
            "result.schema",
            not schema_errors,
            "; ".join(schema_errors) if schema_errors else "DiagramResult schema mismatch",
        )

    result = _mapping(result_value)
    backend = _mapping(result.get("backend"))
    routing = _mapping(result.get("routing"))
    compatibility = _mapping(result.get("compatibility"))
    fallback = _mapping(result.get("fallback"))
    engine = _mapping(result.get("engine_evidence"))
    task = _mapping(result.get("task_verification"))
    _check(checks, errors, "result.status", result.get("adapter_status") == "SUCCESS", "adapter_status is not SUCCESS")
    _check(
        checks,
        errors,
        "result.backend",
        backend.get("selected") == "archify" and backend.get("availability_status") == "AVAILABLE",
        "independent Archify was not selected and available",
    )
    _check(
        checks,
        errors,
        "result.routing",
        routing.get("requested_type") == diagram_type
        and routing.get("engine_type") == diagram_type
        and routing.get("mapping_class") == "A",
        "request did not route losslessly to the expected Archify type",
    )
    _check(
        checks,
        errors,
        "result.compatibility",
        compatibility.get("input_mode") == "native_archify_ir"
        and compatibility.get("migration_status") == "not_needed",
        "native Archify IR was not preserved as the compatibility mode",
    )
    _check(
        checks,
        errors,
        "result.fallback",
        fallback.get("decision") == "not_needed" and fallback.get("selected_backend") is None,
        "E2E unexpectedly selected fallback",
    )
    _check(checks, errors, "result.engine_evidence", engine.get("status") == "pass", "engine evidence is not pass")
    _check(
        checks,
        errors,
        "result.visual_review",
        engine.get("visual_review_status") == "pending",
        "automated visual-check must leave human visual review pending",
    )
    _check(
        checks,
        errors,
        "result.task_verification",
        task.get("authority") == "wuyong-verification-gate"
        and task.get("status") == "not_evaluated"
        and task.get("acceptance_ids") == []
        and task.get("evidence_ids") == [],
        "diagram PASS was incorrectly promoted to task verification PASS",
    )
    _check(checks, errors, "result.errors", result.get("errors") == [], "successful result contains errors")
    phases = _verify_phases(result, checks, errors)
    recomputed_artifacts = _verify_artifacts(result, artifact_path, artifact_dir, phases, checks, errors)
    _check(
        checks,
        errors,
        "output.html",
        artifact_path.is_file() and artifact_path.stat().st_size > 0,
        "requested HTML artifact is missing or empty",
    )
    return {
        "case": diagram_type,
        "status": "pass" if not errors else "fail",
        "started_at_utc": started,
        "ended_at_utc": datetime.now(timezone.utc).isoformat(),
        "command": command,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "stdout_sha256": _sha256_bytes(stdout.encode("utf-8")),
        "stderr_sha256": _sha256_bytes(stderr.encode("utf-8")),
        "stderr_summary": stderr[-4096:],
        "source": source_before,
        "request_path": str(request_path.resolve()),
        "request": request,
        "result_path": str(result_path.resolve()),
        "result_identity": _file_identity(result_path) if result_path.is_file() else None,
        "result": result_value,
        "artifact_path": str(artifact_path.resolve()),
        "recomputed_artifacts": recomputed_artifacts,
        "checks": checks,
        "errors": errors,
    }


def _configuration(args: argparse.Namespace, output_root: Path, temp_root: Path) -> dict[str, Any]:
    def configured_path(value: str | None) -> str | None:
        return str(Path(value).expanduser().resolve()) if value else None

    return {
        "archify_bin": configured_path(args.archify_bin),
        "archify_root": configured_path(args.archify_root),
        "archify_version_override": args.archify_version,
        "node_executable": configured_path(args.node_executable),
        "chrome": configured_path(args.chrome),
        "discovery_mode": "explicit_bin" if args.archify_bin else "configured_root" if args.archify_root else "PATH",
        "quality": args.quality,
        "timeout_seconds": args.timeout_seconds,
        "output_root": str(output_root),
        "temp_root": str(temp_root),
    }


def _validate_environment(args: argparse.Namespace) -> tuple[Path, Path]:
    if not FACADE.is_file() or not RESULT_SCHEMA.is_file():
        raise RunnerError("Diagram Capability facade or DiagramResult schema is missing")
    output_root = _storage_path(Path(args.output_root), "output root")
    temp_root = _storage_path(Path(args.temp_root), "temporary root")
    if output_root == temp_root or _is_within(output_root, temp_root) or _is_within(temp_root, output_root):
        raise RunnerError("output root and temporary root must be separate, non-nested directories")
    archify_root = Path(args.archify_root).expanduser().resolve() if args.archify_root else None
    if archify_root is not None:
        if not archify_root.is_dir():
            raise RunnerError(f"configured Archify root is not a directory: {archify_root}")
        for candidate, label in ((output_root, "output root"), (temp_root, "temporary root")):
            if candidate == archify_root or _is_within(candidate, archify_root):
                raise RunnerError(f"{label} must not be inside the read-only Archify root")
    configured_files = (
        ("archify_bin", "Archify executable"),
        ("node_executable", "Node executable"),
        ("chrome", "Chrome executable"),
    )
    resolved_files: dict[str, Path] = {}
    for attribute, label in configured_files:
        value = getattr(args, attribute)
        if value:
            resolved = Path(value).expanduser().resolve()
            if not resolved.is_file():
                raise RunnerError(f"configured {label} is not a file: {value}")
            resolved_files[attribute] = resolved

    # Facade subprocesses run from per-case directories.  Freeze every
    # configured filesystem path after validation so relative CLI/env values
    # cannot silently change meaning when that child cwd is applied.
    args.archify_root = str(archify_root) if archify_root is not None else None
    for attribute, resolved in resolved_files.items():
        setattr(args, attribute, str(resolved))
    return output_root, temp_root


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        output_root, temp_root = _validate_environment(args)
        validator, schema = _load_result_validator()
        output_root.mkdir(parents=True, exist_ok=True)
        temp_root.mkdir(parents=True, exist_ok=True)
        run_dir = output_root / args.run_id
        run_temp = temp_root / args.run_id
        run_dir.mkdir(exist_ok=False)
        run_temp.mkdir(exist_ok=False)
    except (OSError, RunnerError) as exc:
        print(_stable_json({"status": "blocked", "error": str(exc)}), file=sys.stderr, end="")
        return 2

    started = datetime.now(timezone.utc).isoformat()
    cases: list[dict[str, Any]] = []
    for diagram_type in ("architecture", "workflow"):
        try:
            cases.append(_run_case(diagram_type, args, run_dir, run_temp, validator))
        except Exception as exc:  # Preserve other-case evidence and fail closed.
            cases.append(
                {
                    "case": diagram_type,
                    "status": "fail",
                    "checks": [],
                    "errors": [f"runner exception: {type(exc).__name__}: {exc}"],
                }
            )
    passed = sum(case.get("status") == "pass" for case in cases)
    evidence = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "run_id": args.run_id,
        "status": "pass" if passed == len(cases) else "fail",
        "started_at_utc": started,
        "ended_at_utc": datetime.now(timezone.utc).isoformat(),
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "python": platform.python_version(),
        },
        "configuration": _configuration(args, output_root, temp_root),
        "contract": {
            "runner": _file_identity(RUNNER),
            "facade": _file_identity(FACADE),
            "result_schema": _file_identity(RESULT_SCHEMA),
            "result_schema_id": schema.get("$id"),
        },
        "summary": {"total": len(cases), "passed": passed, "failed": len(cases) - passed},
        "cases": cases,
    }
    evidence_path = run_dir / "archify-e2e-evidence.json"
    try:
        _write_json(evidence_path, evidence)
        evidence_identity = _file_identity(evidence_path)
    except OSError as exc:
        print(
            _stable_json({"status": "blocked", "error": f"could not persist E2E evidence: {exc}"}),
            file=sys.stderr,
            end="",
        )
        return 2
    print(
        _stable_json(
            {
                "status": evidence["status"],
                "summary": evidence["summary"],
                "evidence": evidence_identity,
            }
        ),
        end="",
    )
    return 0 if evidence["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
