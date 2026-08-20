#!/usr/bin/env python3
"""Mouse-skill Diagram Capability facade over the independent Archify CLI.

This module owns request/routing/fallback/evidence adaptation only.  It does
not own an engine IR, schema, layout, routing, renderer, viewer, or visual
validator.  Archify Typed Source and receipts remain provider-owned objects.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Mapping, Sequence


MODULE_ROOT = Path(__file__).resolve().parents[1]
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from adapters.archify_adapter import ArchifyAdapter, ArchifyConfig  # noqa: E402
from compatibility.semantic_patch import PATCH_RESULT_SCHEMA_VERSION, apply_stable_id_patch  # noqa: E402


REQUEST_SCHEMA_VERSION = "wuyong-diagram-request/v1"
RESULT_SCHEMA_VERSION = "wuyong-diagram-result/v1"
PATCH_SCHEMA_VERSION = "wuyong-stable-id-patch/v1"
TASK_VERIFICATION_REASON = "diagram engine evidence does not establish task truth"
MAX_CONTRACT_BYTES = 4 * 1024 * 1024
MAX_STDERR_SUMMARY_CHARS = 4096

OPERATIONS = frozenset({"validate", "deliver", "compare", "patch"})
DIAGRAM_TYPES = frozenset(
    {
        "flowchart",
        "workflow",
        "architecture",
        "component",
        "deployment",
        "topology",
        "data-flow",
        "dataflow",
        "state-machine",
        "sequence",
        "swimlane",
        "dependency",
        "decision-tree",
        "organization",
        "entity-relationship",
        "lifecycle",
        "infographic",
    }
)
SOURCE_FORMATS = frozenset({"archify_typed_ir", "legacy_diagram_spec_1_0"})

ROUTING_TABLE: dict[str, tuple[str | None, str, tuple[str, ...]]] = {
    "architecture": ("architecture", "A", ()),
    "component": ("architecture", "A", ()),
    "deployment": ("architecture", "A", ()),
    "topology": ("architecture", "A", ()),
    "dependency": ("architecture", "A", ()),
    "flowchart": ("workflow", "A", ()),
    "workflow": ("workflow", "A", ()),
    "swimlane": ("workflow", "A", ()),
    "sequence": ("sequence", "A", ()),
    "data-flow": ("dataflow", "A", ()),
    "dataflow": ("dataflow", "A", ()),
    "state-machine": ("lifecycle", "A", ()),
    "lifecycle": ("lifecycle", "A", ()),
    "decision-tree": (
        "workflow",
        "B",
        ("tree-specific hierarchy/layout and non-workflow branch semantics",),
    ),
    "entity-relationship": (
        "architecture",
        "B",
        ("ER cardinality", "entity keys", "entity attributes", "ER-specific notation"),
    ),
    "organization": (None, "C", ("organization reporting semantics are unsupported",)),
    "infographic": (None, "C", ("free-form infographic layout is unsupported",)),
}

ADAPTER_STATUSES = frozenset(
    {
        "SUCCESS",
        "INVALID_REQUEST",
        "UNAVAILABLE",
        "VERSION_UNSUPPORTED",
        "CAPABILITY_UNSUPPORTED",
        "INVOCATION_FAILED",
        "VALIDATION_FAILED",
        "DELIVERY_FAILED",
        "EXPORT_FAILED",
        "VISUAL_CHECK_FAILED",
        "COMPARISON_FAILED",
        "PATCH_FAILED",
        "LEGACY_FALLBACK_FAILED",
    }
)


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


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_contract_json(path: Path, label: str) -> Any:
    with path.open("rb") as stream:
        data = stream.read(MAX_CONTRACT_BYTES + 1)
    if len(data) > MAX_CONTRACT_BYTES:
        raise ValueError(f"{label} exceeds the {MAX_CONTRACT_BYTES}-byte contract limit")
    return _strict_json_loads(data.decode("utf-8"))


def _read_contract_text(path: Path, label: str) -> str:
    with path.open("rb") as stream:
        data = stream.read(MAX_CONTRACT_BYTES + 1)
    if len(data) > MAX_CONTRACT_BYTES:
        raise ValueError(f"{label} exceeds the {MAX_CONTRACT_BYTES}-byte contract limit")
    return data.decode("utf-8")


def _file_identity(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def _artifact_identity(path: Path, role: str, source_phase: str) -> dict[str, Any]:
    size, digest = _file_identity(path)
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return {
        "role": role,
        "path": str(path.resolve()),
        "media_type": media_type,
        "bytes": size,
        "sha256": digest,
        "receipt_digest_match": None,
        "source_phase": source_phase,
    }


def _identity_matches(path: Path, expected: Mapping[str, Any]) -> bool:
    try:
        size, digest = _file_identity(path)
    except OSError:
        return False
    return size == expected.get("bytes") and digest == expected.get("sha256")


def route_diagram_type(
    diagram_type: str,
    operation: str,
    visual_check: str,
    quality: str = "showcase",
    export_requested: bool = False,
) -> dict[str, Any]:
    engine_type, mapping_class, loss = ROUTING_TABLE[diagram_type]
    capabilities: list[str] = []
    if operation == "validate":
        capabilities.append("validate")
    elif operation == "deliver":
        capabilities.extend(("validate", "deliver"))
    elif operation == "compare":
        capabilities.append("compare")
    elif operation == "patch":
        capabilities.extend(("stable-id-patch", "validate", "deliver"))
    if visual_check == "required":
        capabilities.append("visual-check")
    if export_requested:
        capabilities.append("export")
    capabilities.append(f"quality:{quality}")
    if engine_type:
        capabilities.append(f"type:{engine_type}")
    return {
        "requested_type": diagram_type,
        "engine_type": engine_type,
        "mapping_class": mapping_class,
        "semantic_loss": list(loss),
        "required_capabilities": list(dict.fromkeys(capabilities)),
    }


def _unknown_fields(value: Mapping[str, Any], allowed: set[str], prefix: str, errors: list[str]) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        errors.append(f"{prefix} contains unsupported fields: {', '.join(unknown)}")


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _nonnegative_int(value: Any, default: int = 0) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else default


def _validate_source_reference(value: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(value, dict):
        errors.append(f"{prefix} must be an object")
        return
    _unknown_fields(value, {"format", "path"}, prefix, errors)
    if value.get("format") not in SOURCE_FORMATS:
        errors.append(f"{prefix}.format is unsupported")
    path_value = value.get("path")
    if not _nonempty_string(path_value):
        errors.append(f"{prefix}.path must be a non-empty string")
    elif not Path(path_value).expanduser().is_file():
        errors.append(f"{prefix}.path does not identify an existing file")


def _validate_patch_document(path_value: str, errors: list[str]) -> None:
    try:
        payload = _read_contract_json(Path(path_value), "patch envelope")
    except (OSError, UnicodeError, ValueError) as exc:
        errors.append(f"patch.path is not readable canonical JSON: {exc}")
        return
    if not isinstance(payload, dict):
        errors.append("patch document must be an object")
        return
    _unknown_fields(payload, {"schema_version", "operations"}, "patch document", errors)
    if payload.get("schema_version") != PATCH_SCHEMA_VERSION:
        errors.append(f"patch document schema_version must be {PATCH_SCHEMA_VERSION}")
    operations = payload.get("operations")
    if not isinstance(operations, list) or not operations:
        errors.append("patch document operations must be a non-empty list")
        return
    seen: set[str] = set()
    for index, operation in enumerate(operations):
        prefix = f"patch operation[{index}]"
        if not isinstance(operation, dict):
            errors.append(f"{prefix} must be an object")
            continue
        _unknown_fields(
            operation,
            {"op", "target_id", "target_kind", "match_policy", "changes"},
            prefix,
            errors,
        )
        identity = json.dumps(operation, ensure_ascii=False, sort_keys=True)
        if identity in seen:
            errors.append(f"{prefix} duplicates an earlier operation")
        seen.add(identity)
        if operation.get("op") != "set_by_id":
            errors.append(f"{prefix}.op must be set_by_id")
        if operation.get("target_kind") not in {"node", "relationship"}:
            errors.append(f"{prefix}.target_kind must be node or relationship")
        if not _nonempty_string(operation.get("target_id")):
            errors.append(f"{prefix}.target_id must be non-empty")
        if operation.get("match_policy") != "exactly_one":
            errors.append(f"{prefix}.match_policy must be exactly_one")
        changes = operation.get("changes")
        if not isinstance(changes, dict) or not changes:
            errors.append(f"{prefix}.changes must be a non-empty object")
        elif "id" in changes:
            errors.append(f"{prefix}.changes cannot modify id")


def _validate_export_request(value: Any, errors: list[str]) -> None:
    if not isinstance(value, dict):
        errors.append("output.export must be an object")
        return
    _unknown_fields(value, {"svg_path", "png_path", "theme"}, "output.export", errors)
    svg_path = value.get("svg_path")
    png_path = value.get("png_path")
    if not _nonempty_string(svg_path) or Path(svg_path).suffix.casefold() != ".svg":
        errors.append("output.export.svg_path must be a non-empty .svg path")
    if not _nonempty_string(png_path) or Path(png_path).suffix.casefold() != ".png":
        errors.append("output.export.png_path must be a non-empty .png path")
    if value.get("theme") not in {"light", "dark"}:
        errors.append("output.export.theme must be light or dark")
    if _nonempty_string(svg_path) and _nonempty_string(png_path):
        if _paths_alias(Path(svg_path).expanduser(), Path(png_path).expanduser()):
            errors.append("output.export SVG and PNG paths must be distinct")


def validate_diagram_request(request: Any) -> list[str]:
    """Validate the complete MouseSkill DiagramRequest v1 contract."""

    errors: list[str] = []
    if not isinstance(request, dict):
        return ["DiagramRequest must be a JSON object"]
    _unknown_fields(
        request,
        {
            "schema_version",
            "request_id",
            "operation",
            "diagram_type",
            "source",
            "baseline",
            "patch",
            "output",
            "repository",
            "backend_policy",
        },
        "request",
        errors,
    )
    if request.get("schema_version") != REQUEST_SCHEMA_VERSION:
        errors.append(f"schema_version must be {REQUEST_SCHEMA_VERSION}")
    if not _nonempty_string(request.get("request_id")):
        errors.append("request_id must be a non-empty string")
    operation = request.get("operation")
    if operation not in OPERATIONS:
        errors.append("operation is unsupported")
    diagram_type = request.get("diagram_type")
    if diagram_type not in DIAGRAM_TYPES:
        errors.append("diagram_type is unsupported")
    _validate_source_reference(request.get("source"), "source", errors)

    output = request.get("output")
    if not isinstance(output, dict):
        errors.append("output must be an object")
        output = {}
    else:
        _unknown_fields(
            output,
            {"artifact_path", "patched_source_path", "export", "quality", "visual_check"},
            "output",
            errors,
        )
    if output.get("quality") not in {"standard", "showcase", "legacy_basic"}:
        errors.append("output.quality must be standard, showcase, or legacy_basic")
    if output.get("visual_check") not in {"required", "skip"}:
        errors.append("output.visual_check must be required or skip")
    export_request = output.get("export")
    if export_request is not None:
        _validate_export_request(export_request, errors)

    baseline = request.get("baseline")
    patch_reference = request.get("patch")
    if operation == "validate":
        if baseline is not None:
            errors.append("validate does not accept baseline")
        if patch_reference is not None:
            errors.append("validate does not accept patch")
        if "artifact_path" in output or "patched_source_path" in output or "export" in output:
            errors.append("validate does not accept artifact_path, patched_source_path, or export")
        if output.get("visual_check") not in {None, "skip"}:
            errors.append("validate requires visual_check=skip")
    elif operation == "deliver":
        if baseline is not None:
            errors.append("deliver does not accept baseline")
        if patch_reference is not None:
            errors.append("deliver does not accept patch")
        if not _nonempty_string(output.get("artifact_path")):
            errors.append("deliver requires output.artifact_path")
        elif Path(output["artifact_path"]).suffix.casefold() != ".html":
            errors.append("deliver output.artifact_path must end with .html")
        if "patched_source_path" in output:
            errors.append("deliver does not accept output.patched_source_path")
        source_path = request.get("source", {}).get("path") if isinstance(request.get("source"), dict) else None
        if _nonempty_string(source_path) and _nonempty_string(output.get("artifact_path")):
            if Path(source_path).expanduser().resolve() == Path(output["artifact_path"]).expanduser().resolve():
                errors.append("deliver artifact must not overwrite source")
    elif operation == "compare":
        _validate_source_reference(baseline, "baseline", errors)
        if patch_reference is not None:
            errors.append("compare does not accept patch")
        if diagram_type != "architecture":
            errors.append("compare supports diagram_type=architecture only")
        source_reference = request.get("source")
        if isinstance(source_reference, dict) and source_reference.get("format") != "archify_typed_ir":
            errors.append("compare source/head must use archify_typed_ir")
        if isinstance(baseline, dict) and baseline.get("format") != "archify_typed_ir":
            errors.append("compare baseline/base must use archify_typed_ir")
        if not _nonempty_string(output.get("artifact_path")):
            errors.append("compare requires output.artifact_path")
        elif Path(output["artifact_path"]).suffix.casefold() != ".html":
            errors.append("compare output.artifact_path must end with .html")
        if "patched_source_path" in output:
            errors.append("compare does not accept output.patched_source_path")
        if _nonempty_string(output.get("artifact_path")):
            artifact = Path(output["artifact_path"]).expanduser().resolve()
            source_path = request.get("source", {}).get("path") if isinstance(request.get("source"), dict) else None
            baseline_path = baseline.get("path") if isinstance(baseline, dict) else None
            if _nonempty_string(source_path) and artifact == Path(source_path).expanduser().resolve():
                errors.append("compare artifact must not overwrite source/head")
            if _nonempty_string(baseline_path) and artifact == Path(baseline_path).expanduser().resolve():
                errors.append("compare artifact must not overwrite baseline/base")
    elif operation == "patch":
        if baseline is not None:
            errors.append("patch does not accept baseline")
        source_reference = request.get("source")
        if isinstance(source_reference, dict) and source_reference.get("format") != "archify_typed_ir":
            errors.append("the v1 stable-ID patch transaction requires archify_typed_ir source")
        if not isinstance(patch_reference, dict):
            errors.append("patch operation requires a patch reference")
        else:
            _unknown_fields(patch_reference, {"format", "path"}, "patch", errors)
            if patch_reference.get("format") != PATCH_SCHEMA_VERSION:
                errors.append(f"patch.format must be {PATCH_SCHEMA_VERSION}")
            if not _nonempty_string(patch_reference.get("path")):
                errors.append("patch.path must be a non-empty string")
            elif not Path(patch_reference["path"]).expanduser().is_file():
                errors.append("patch.path does not identify an existing file")
            else:
                _validate_patch_document(patch_reference["path"], errors)
        if not _nonempty_string(output.get("artifact_path")):
            errors.append("patch requires output.artifact_path")
        elif Path(output["artifact_path"]).suffix.casefold() != ".html":
            errors.append("patch output.artifact_path must end with .html")
        if not _nonempty_string(output.get("patched_source_path")):
            errors.append("patch requires output.patched_source_path")
        elif Path(output["patched_source_path"]).suffix.casefold() != ".json":
            errors.append("patch output.patched_source_path must end with .json")
        source_path = request.get("source", {}).get("path") if isinstance(request.get("source"), dict) else None
        if _nonempty_string(source_path) and _nonempty_string(output.get("patched_source_path")):
            if Path(source_path).expanduser().resolve() == Path(output["patched_source_path"]).expanduser().resolve():
                errors.append("patch output must not overwrite source")
        if isinstance(patch_reference, dict) and _nonempty_string(patch_reference.get("path")):
            patch_envelope = Path(patch_reference["path"]).expanduser().resolve()
            if _nonempty_string(output.get("patched_source_path")) and patch_envelope == Path(output["patched_source_path"]).expanduser().resolve():
                errors.append("patched source must not overwrite the patch envelope")
            if _nonempty_string(output.get("artifact_path")) and patch_envelope == Path(output["artifact_path"]).expanduser().resolve():
                errors.append("patch artifact must not overwrite the patch envelope")
        if _nonempty_string(output.get("artifact_path")):
            artifact = Path(output["artifact_path"]).expanduser().resolve()
            if _nonempty_string(source_path) and artifact == Path(source_path).expanduser().resolve():
                errors.append("patch artifact must not overwrite source")
            if _nonempty_string(output.get("patched_source_path")) and artifact == Path(output["patched_source_path"]).expanduser().resolve():
                errors.append("patch artifact and patched source must be different paths")

    repository = request.get("repository")
    if repository is not None:
        if not isinstance(repository, dict):
            errors.append("repository must be an object or null")
        else:
            _unknown_fields(repository, {"root"}, "repository", errors)
            if not _nonempty_string(repository.get("root")):
                errors.append("repository.root must be a non-empty string")
            elif not Path(repository["root"]).expanduser().is_dir():
                errors.append("repository.root must identify an existing directory")

    policy = request.get("backend_policy")
    if not isinstance(policy, dict):
        errors.append("backend_policy must be an object")
    else:
        _unknown_fields(policy, {"mode", "legacy_fallback", "semantic_loss"}, "backend_policy", errors)
        if policy.get("mode") not in {"archify_required", "archify_preferred"}:
            errors.append("backend_policy.mode is unsupported")
        if policy.get("legacy_fallback") not in {"allow", "deny"}:
            errors.append("backend_policy.legacy_fallback is unsupported")
        if policy.get("semantic_loss") not in {"reject", "allow"}:
            errors.append("backend_policy.semantic_loss is unsupported")

    if output.get("visual_check") == "required" and _nonempty_string(output.get("artifact_path")):
        artifact_parent = Path(output["artifact_path"]).expanduser().resolve().parent
        protected_references: list[tuple[str, Any]] = [
            ("source", request.get("source")),
            ("baseline", request.get("baseline")),
            ("patch", request.get("patch")),
        ]
        for label, reference in protected_references:
            if isinstance(reference, dict) and _nonempty_string(reference.get("path")):
                if Path(reference["path"]).expanduser().resolve().parent == artifact_parent:
                    errors.append(f"visual-check artifact directory must be isolated from {label} directory")
        if _nonempty_string(output.get("patched_source_path")):
            if Path(output["patched_source_path"]).expanduser().resolve().parent == artifact_parent:
                errors.append("visual-check artifact directory must be isolated from patched source directory")

    if operation == "compare" and _nonempty_string(output.get("artifact_path")):
        receipt_path = Path(output["artifact_path"]).expanduser().resolve().with_suffix(".receipt.json")
        for label, reference in (("source/head", request.get("source")), ("baseline/base", request.get("baseline"))):
            if isinstance(reference, dict) and _nonempty_string(reference.get("path")):
                if _paths_alias(receipt_path, Path(reference["path"])):
                    errors.append(f"compare receipt must not overwrite {label}")

    if isinstance(export_request, dict):
        export_paths = [
            Path(export_request[name]).expanduser().resolve()
            for name in ("svg_path", "png_path")
            if _nonempty_string(export_request.get(name))
        ]
        protected_paths: list[tuple[str, Path]] = []
        for label, reference in (
            ("source", request.get("source")),
            ("baseline", request.get("baseline")),
            ("patch", request.get("patch")),
        ):
            if isinstance(reference, dict) and _nonempty_string(reference.get("path")):
                protected_paths.append((label, Path(reference["path"]).expanduser().resolve()))
        for label in ("artifact_path", "patched_source_path"):
            if _nonempty_string(output.get(label)):
                protected_paths.append((label, Path(output[label]).expanduser().resolve()))
        if operation == "compare" and _nonempty_string(output.get("artifact_path")):
            protected_paths.append(
                ("compare receipt", Path(output["artifact_path"]).expanduser().resolve().with_suffix(".receipt.json"))
            )
        if output.get("visual_check") == "required" and _nonempty_string(output.get("artifact_path")):
            artifact = Path(output["artifact_path"]).expanduser().resolve()
            stem = artifact.with_suffix("")
            protected_paths.extend(
                [
                    ("visual receipt", Path(f"{stem}.visual-check.json")),
                    ("visual contact sheet", Path(f"{stem}.visual-check.html")),
                    ("visual screenshot", Path(f"{stem}.visual-check.1440x900.light.png")),
                    ("visual screenshot", Path(f"{stem}.visual-check.1440x900.dark.png")),
                    ("visual screenshot", Path(f"{stem}.visual-check.2048x1320.light.png")),
                    ("visual screenshot", Path(f"{stem}.visual-check.2048x1320.dark.png")),
                ]
            )
        for export_path in export_paths:
            for label, protected in protected_paths:
                if _paths_alias(export_path, protected):
                    errors.append(f"output.export path must not overwrite {label}")
    return errors


def _task_verification() -> dict[str, Any]:
    return {
        "authority": "wuyong-verification-gate",
        "status": "not_evaluated",
        "acceptance_ids": [],
        "evidence_ids": [],
        "reason": TASK_VERIFICATION_REASON,
    }


def _invalid_result(request: Any, errors: Sequence[str]) -> dict[str, Any]:
    payload = request if isinstance(request, dict) else {}
    request_id = payload.get("request_id") if _nonempty_string(payload.get("request_id")) else "invalid-request"
    requested_type = payload.get("diagram_type") if _nonempty_string(payload.get("diagram_type")) else "unknown"
    return {
        "schema_version": RESULT_SCHEMA_VERSION,
        "request_id": request_id,
        "adapter_status": "INVALID_REQUEST",
        "backend": {
            "selected": "none",
            "availability_status": "NOT_EVALUATED",
            "version": None,
            "capability_source": "unknown",
        },
        "routing": {
            "requested_type": requested_type,
            "engine_type": None,
            "mapping_class": "UNCLASSIFIED",
            "semantic_loss": [],
            "required_capabilities": [],
        },
        "compatibility": {"input_mode": "unknown", "migration_status": "failed", "warnings": []},
        "fallback": {"decision": "not_needed", "reason_code": None, "original_status": None, "selected_backend": None},
        "engine_evidence": {
            "status": "not_run",
            "phases": [],
            "artifacts": [],
            "diagnostics": [],
            "visual_review_status": "not_applicable",
        },
        "task_verification": _task_verification(),
        "warnings": [],
        "errors": list(errors),
    }


def _base_result(request: Mapping[str, Any], routing: Mapping[str, Any]) -> dict[str, Any]:
    source_format = request["source"]["format"]
    visual_status = (
        "not_applicable"
        if request["operation"] == "validate"
        else "pending"
        if request["output"]["visual_check"] == "required"
        else "not_requested"
    )
    return {
        "schema_version": RESULT_SCHEMA_VERSION,
        "request_id": request["request_id"],
        "adapter_status": "CAPABILITY_UNSUPPORTED",
        "backend": {
            "selected": "none",
            "availability_status": "NOT_EVALUATED",
            "version": None,
            "capability_source": "unknown",
        },
        "routing": dict(routing),
        "compatibility": {
            "input_mode": "native_archify_ir" if source_format == "archify_typed_ir" else "legacy_diagram_spec_1_0",
            "migration_status": "not_needed" if source_format == "archify_typed_ir" else "unsupported",
            "warnings": [],
        },
        "fallback": {"decision": "not_needed", "reason_code": None, "original_status": None, "selected_backend": None},
        "engine_evidence": {
            "status": "not_run",
            "phases": [],
            "artifacts": [],
            "diagnostics": [],
            "visual_review_status": visual_status,
        },
        "task_verification": _task_verification(),
        "warnings": [],
        "errors": [],
    }


def _receipt_evidence(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {"parse_status": "not_expected", "schema_version": None, "ok": None, "command": None, "sha256": None, "raw": None}
    valid = value.get("valid") is True
    raw = value.get("raw") if valid and isinstance(value.get("raw"), dict) else None
    return {
        "parse_status": "valid" if valid else "invalid",
        "schema_version": value.get("schema_version")
        if isinstance(value.get("schema_version"), (int, str)) and not isinstance(value.get("schema_version"), bool)
        else None,
        "ok": value.get("ok") if isinstance(value.get("ok"), bool) else None,
        "command": value.get("command") if isinstance(value.get("command"), str) else None,
        "sha256": value.get("sha256") if isinstance(value.get("sha256"), str) else None,
        "raw": raw,
    }


def _normalize_phase(value: Mapping[str, Any], phase_override: str | None = None) -> dict[str, Any]:
    returncode = value.get("returncode") if isinstance(value.get("returncode"), int) and not isinstance(value.get("returncode"), bool) else None
    status = value.get("status")
    if status not in {"pass", "fail", "skipped", "unverified"}:
        status = "pass" if returncode == 0 and not value.get("timed_out") and not value.get("launch_error") else "fail"
    termination_reason = str(value.get("termination_reason") or "unknown")
    if termination_reason not in {
        "completed",
        "timeout",
        "stdout_limit",
        "stderr_limit",
        "stdout_stderr_limit",
        "capture_error",
        "invalid_configuration",
        "runner_error",
        "not_applicable",
        "unknown",
    }:
        termination_reason = "unknown"
    return {
        "phase": phase_override or str(value.get("phase") or "probe"),
        "status": status,
        "argv": [str(item) for item in value.get("argv", [])] if isinstance(value.get("argv"), list) else [],
        "returncode": returncode,
        "timed_out": bool(value.get("timed_out", False)),
        "stdout_sha256": value.get("stdout_sha256") if isinstance(value.get("stdout_sha256"), str) else None,
        "stderr_summary": str(value.get("stderr_summary") or ""),
        "stderr_sha256": value.get("stderr_sha256") if isinstance(value.get("stderr_sha256"), str) else None,
        "stdout_bytes": _nonnegative_int(value.get("stdout_bytes")),
        "stderr_bytes": _nonnegative_int(value.get("stderr_bytes")),
        "stdout_truncated": bool(value.get("stdout_truncated", False)),
        "stderr_truncated": bool(value.get("stderr_truncated", False)),
        "termination_reason": termination_reason,
        "launch_error": str(value["launch_error"]) if value.get("launch_error") else None,
        "duration_ms": _nonnegative_int(value.get("duration_ms")),
        "receipt_error": str(value["receipt_error"]) if value.get("receipt_error") else None,
        "receipt": _receipt_evidence(value.get("receipt")),
    }


def _normalize_diagnostic(value: Mapping[str, Any], source: str, phase: str | None) -> dict[str, Any]:
    severity = str(value.get("severity") or "error").lower()
    if severity not in {"error", "warning", "info"}:
        severity = "error"
    return {
        "code": str(value.get("code")) if value.get("code") is not None else None,
        "severity": severity,
        "message": str(value.get("message") or "diagram backend diagnostic"),
        "source": source,
        "path": str(value.get("path")) if value.get("path") is not None else None,
        "phase": phase,
        "subject": value.get("subject") if isinstance(value.get("subject"), dict) else {},
        "evidence": value.get("evidence") if isinstance(value.get("evidence"), dict) else {},
        "supported_fixes": [str(item) for item in value.get("supported_fixes", [])]
        if isinstance(value.get("supported_fixes"), list)
        else [],
        "engine_details": value.get("engine_details") if isinstance(value.get("engine_details"), dict) else None,
        "raw": dict(value),
    }


def _append_artifact(result: dict[str, Any], value: Mapping[str, Any], phase: str, success: bool) -> None:
    path_value = value.get("path")
    if not _nonempty_string(path_value):
        return
    try:
        resolved = str(Path(path_value).resolve())
    except (OSError, ValueError):
        return
    for existing in result["engine_evidence"]["artifacts"]:
        if str(Path(existing["path"]).resolve()) == resolved:
            return
    role = str(value.get("role") or "diagram_artifact")
    receipt_match: bool | None = None
    if success and phase in {"deliver", "compare"}:
        receipt_match = True
    elif success and phase == "export" and role in {"diagram_svg", "diagram_png"}:
        receipt_match = True
    elif success and phase == "visual-check" and role in {"diagram_html", "visual_receipt"}:
        receipt_match = True
    elif success and phase == "patch" and role == "patched_source":
        receipt_match = True
    result["engine_evidence"]["artifacts"].append(
        {
            "role": role,
            "path": resolved,
            "media_type": str(value.get("media_type") or mimetypes.guess_type(resolved)[0] or "application/octet-stream"),
            "bytes": _nonnegative_int(value.get("bytes")),
            "sha256": str(value.get("sha256"))
            if isinstance(value.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", value["sha256"])
            else _sha256_bytes(b""),
            "receipt_digest_match": receipt_match,
            "source_phase": phase,
        }
    )


def _append_outcome(result: dict[str, Any], outcome: Mapping[str, Any], phase_name: str, source: str) -> None:
    phase = outcome.get("phase")
    if isinstance(phase, dict):
        result["engine_evidence"]["phases"].append(_normalize_phase(phase, phase_name))
        diagnostics = phase.get("diagnostics")
        if isinstance(diagnostics, list):
            for diagnostic in diagnostics:
                if isinstance(diagnostic, dict):
                    result["engine_evidence"]["diagnostics"].append(
                        _normalize_diagnostic(diagnostic, source, phase_name)
                    )
    diagnostics = outcome.get("diagnostics")
    if isinstance(diagnostics, list):
        for diagnostic in diagnostics:
            if isinstance(diagnostic, dict):
                result["engine_evidence"]["diagnostics"].append(_normalize_diagnostic(diagnostic, source, phase_name))
    artifacts = outcome.get("artifacts")
    if phase_name != "validate" and isinstance(artifacts, list):
        for artifact in artifacts:
            if isinstance(artifact, dict):
                _append_artifact(result, artifact, phase_name, outcome.get("status") == "SUCCESS")


def _probe_phases(result: dict[str, Any], probe: Mapping[str, Any]) -> None:
    observations = probe.get("observations")
    if not isinstance(observations, list):
        return
    for observation in observations:
        if isinstance(observation, dict):
            result["engine_evidence"]["phases"].append(_normalize_phase(observation, "probe"))


def _synthetic_phase(
    phase: str,
    status: str,
    payload: Any,
    stderr: str = "",
    *,
    receipt_schema: str | None = None,
) -> dict[str, Any]:
    encoded = _stable_json(payload).encode("utf-8")
    result = {
        "phase": phase,
        "status": status,
        "argv": [],
        "returncode": 0 if status == "pass" else 1,
        "timed_out": False,
        "stdout_sha256": _sha256_bytes(encoded),
        "stderr_sha256": _sha256_bytes(stderr.encode("utf-8")),
        "stdout_bytes": len(encoded),
        "stderr_bytes": len(stderr.encode("utf-8")),
        "stdout_truncated": False,
        "stderr_truncated": False,
        "termination_reason": "not_applicable",
        "launch_error": None,
        "duration_ms": 0,
        "stderr_summary": stderr,
        "receipt_error": None,
    }
    if receipt_schema is not None:
        result["receipt"] = {
            "valid": True,
            "schema_version": receipt_schema,
            "ok": status == "pass",
            "command": phase,
            "sha256": result["stdout_sha256"],
            "raw": payload,
        }
    return result


class LegacyDiagramBackend:
    """Narrow compatibility wrapper around the pre-0.2 DiagramSpec tools."""

    def supports(self, request: Mapping[str, Any]) -> tuple[bool, str | None]:
        if request["source"]["format"] != "legacy_diagram_spec_1_0":
            return False, "legacy backend only accepts explicit legacy_diagram_spec_1_0 input"
        if request["operation"] not in {"validate", "deliver"}:
            return False, "legacy backend supports validate and staged deliver only"
        if request["output"]["visual_check"] != "skip":
            return False, "legacy backend has no visual-check capability"
        if request["output"]["quality"] != "legacy_basic":
            return False, "legacy backend supports quality=legacy_basic only"
        if request.get("repository") is not None:
            return False, "legacy backend has no repo-root-aware validation"
        try:
            spec = _read_contract_json(Path(request["source"]["path"]), "legacy DiagramSpec")
        except (OSError, UnicodeError, ValueError) as exc:
            return False, f"legacy DiagramSpec is unreadable: {exc}"
        if not isinstance(spec, dict) or spec.get("schema_version") != "1.0":
            return False, "legacy backend requires DiagramSpec schema_version 1.0"
        if spec.get("kind") != request["diagram_type"]:
            return False, "legacy DiagramSpec kind does not match request diagram_type"
        if request["operation"] == "deliver":
            diagram_id = spec.get("diagram_id")
            if not self._safe_diagram_id(diagram_id):
                return False, "legacy DiagramSpec diagram_id must be a safe basename"
            output = Path(request["output"]["artifact_path"]).resolve()
            targets = self._delivery_targets(output.parent, str(diagram_id))
            if output != targets["html"]:
                return False, "legacy artifact_path must be <diagram_id>.html"
            source = Path(request["source"]["path"]).resolve()
            for target in targets.values():
                if target.exists():
                    return False, f"legacy staged delivery refuses to overwrite existing target: {target.name}"
                if target == source:
                    return False, "legacy staged delivery target aliases the source"
        return True, None

    @staticmethod
    def _safe_diagram_id(value: Any) -> bool:
        if not isinstance(value, str) or not value or len(value) > 120 or value in {".", ".."}:
            return False
        if value.endswith((".", " ")):
            return False
        reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{index}" for index in range(1, 10)), *(f"LPT{index}" for index in range(1, 10))}
        if value.split(".", 1)[0].upper() in reserved:
            return False
        return Path(value).name == value and not Path(value).is_absolute() and "/" not in value and "\\" not in value and ":" not in value

    @staticmethod
    def _delivery_targets(parent: Path, diagram_id: str) -> dict[str, Path]:
        return {
            "diagram_spec": parent / f"{diagram_id}.diagram.json",
            "svg": parent / f"{diagram_id}.svg",
            "html": parent / f"{diagram_id}.html",
            "validation": parent / f"{diagram_id}.validation.json",
            "manifest": parent / f"{diagram_id}.manifest.json",
        }

    def execute(self, request: Mapping[str, Any]) -> dict[str, Any]:
        scripts_root = MODULE_ROOT / "scripts"
        if str(scripts_root) not in sys.path:
            sys.path.insert(0, str(scripts_root))
        try:
            from render_diagram import render_outputs  # type: ignore
            from validate_diagram import validate_spec  # type: ignore

            source = Path(request["source"]["path"]).resolve()
            source_bytes, source_sha256 = _file_identity(source)
            source_identity = {"bytes": source_bytes, "sha256": source_sha256}
            spec = _read_contract_json(source, "legacy DiagramSpec")
            if not isinstance(spec, dict):
                raise ValueError("legacy DiagramSpec must be an object")
            report = validate_spec(spec)
            diagnostics = [
                {"code": "legacy/validation", "severity": "error", "message": str(message)}
                for message in report.get("errors", [])
            ]
            diagnostics.extend(
                {"code": "legacy/validation", "severity": "warning", "message": str(message)}
                for message in report.get("warnings", [])
            )
            if report.get("final_decision") != "pass":
                return {
                    "status": "LEGACY_FALLBACK_FAILED",
                    "reason": "legacy DiagramSpec validation failed",
                    "phase": _synthetic_phase("legacy", "fail", report, "legacy validation failed"),
                    "diagnostics": diagnostics,
                    "artifacts": [],
                }
            if request["operation"] == "validate":
                return {
                    "status": "SUCCESS",
                    "phase": _synthetic_phase("legacy", "pass", report),
                    "diagnostics": diagnostics,
                    "artifacts": [],
                }
            output = Path(request["output"]["artifact_path"]).resolve()
            diagram_id = str(spec["diagram_id"])
            if not self._safe_diagram_id(diagram_id):
                raise ValueError("legacy DiagramSpec diagram_id must remain a safe basename")
            final_targets = self._delivery_targets(output.parent, diagram_id)
            if output != final_targets["html"]:
                raise ValueError("legacy artifact_path must remain <diagram_id>.html")
            if any(target.exists() or target == source for target in final_targets.values()):
                raise ValueError("legacy delivery target appeared, aliases source, or would overwrite an existing file")
            output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=f".{diagram_id}.legacy-stage-", dir=str(output.parent)) as temporary:
                stage = Path(temporary)
                manifest = render_outputs(source, stage, {"svg", "html"}, validate=True)
                expected_outputs = {
                    "diagram_spec": f"{diagram_id}.diagram.json",
                    "svg": f"{diagram_id}.svg",
                    "html": f"{diagram_id}.html",
                    "validation": f"{diagram_id}.validation.json",
                    "manifest": f"{diagram_id}.manifest.json",
                }
                if manifest.get("validation_status") != "pass":
                    raise ValueError("legacy staged manifest validation_status is not pass")
                for role, name in expected_outputs.items():
                    if manifest.get("outputs", {}).get(role) != name:
                        raise ValueError(f"legacy staged manifest is missing exact {role} output")
                    candidate = stage / name
                    if not candidate.is_file() or candidate.is_symlink():
                        raise ValueError(f"legacy staged {role} is not a regular file")
                validation = _read_contract_json(stage / expected_outputs["validation"], "legacy validation report")
                if not isinstance(validation, dict) or validation.get("final_decision") != "pass":
                    raise ValueError("legacy staged validation report is not pass")
                html = _read_contract_text(stage / expected_outputs["html"], "legacy HTML")
                if expected_outputs["svg"] not in html:
                    raise ValueError("legacy staged HTML does not reference its staged SVG")
                if not _identity_matches(source, source_identity):
                    raise ValueError("legacy DiagramSpec identity changed during staged rendering")
                published: list[Path] = []
                try:
                    for role, target in final_targets.items():
                        if target.exists():
                            raise FileExistsError(f"legacy target appeared before publish: {target.name}")
                        staged = stage / expected_outputs[role]
                        os.link(staged, target)
                        published.append(target)
                    if not _identity_matches(source, source_identity):
                        raise ValueError("legacy DiagramSpec identity changed during publish")
                except Exception:
                    for target in reversed(published):
                        if target in final_targets.values() and target.exists():
                            target.unlink()
                    raise
            artifacts = []
            for role, target in final_targets.items():
                identity = _artifact_identity(target, f"legacy_{role}", "legacy")
                artifacts.append({key: value for key, value in identity.items() if key not in {"receipt_digest_match", "source_phase"}})
            return {
                "status": "SUCCESS",
                "phase": _synthetic_phase("legacy", "pass", {"report": report, "manifest": manifest}),
                "diagnostics": diagnostics,
                "artifacts": artifacts,
            }
        except Exception as exc:  # noqa: BLE001
            message = f"legacy backend failed: {exc}"
            return {
                "status": "LEGACY_FALLBACK_FAILED",
                "reason": message,
                "phase": _synthetic_phase("legacy", "fail", {"error": message}, message),
                "diagnostics": [{"code": "legacy/failure", "severity": "error", "message": message}],
                "artifacts": [],
            }


def _capability_source(version_source: Any) -> str:
    if version_source == "package_metadata":
        return "package_metadata"
    if version_source == "configured":
        return "known_version_contract"
    return "unknown"


def _finish_failure(result: dict[str, Any], status: str, reason: str) -> dict[str, Any]:
    result["adapter_status"] = status if status in ADAPTER_STATUSES else "INVOCATION_FAILED"
    result["engine_evidence"]["status"] = "fail"
    result["fallback"].update(
        {"decision": "ineligible", "reason_code": None, "original_status": result["adapter_status"], "selected_backend": None}
    )
    result["errors"].append(reason)
    return result


def _legacy_fallback(
    result: dict[str, Any],
    request: Mapping[str, Any],
    original_status: str,
    reason_code: str,
    reason: str,
    backend: LegacyDiagramBackend,
) -> dict[str, Any]:
    result["adapter_status"] = original_status
    result["backend"]["availability_status"] = original_status
    result["fallback"].update(
        {"decision": "ineligible", "reason_code": reason_code, "original_status": original_status, "selected_backend": None}
    )
    policy = request["backend_policy"]
    if policy["mode"] != "archify_preferred" or policy["legacy_fallback"] != "allow":
        result["fallback"]["decision"] = "denied"
        result["errors"].append(reason)
        return result
    supported, unsupported_reason = backend.supports(request)
    if not supported:
        result["fallback"]["decision"] = "ineligible"
        result["errors"].append(f"{reason}; {unsupported_reason}")
        return result
    quality_warning = "legacy_basic provides only legacy validation and is not an Archify standard/showcase profile"
    result["warnings"].extend((reason, quality_warning))
    result["compatibility"]["warnings"].append(quality_warning)
    outcome = backend.execute(request)
    _append_outcome(result, outcome, "legacy", "legacy")
    if outcome.get("status") != "SUCCESS":
        result["adapter_status"] = "LEGACY_FALLBACK_FAILED"
        result["fallback"].update({"decision": "failed", "selected_backend": "legacy"})
        result["backend"]["selected"] = "legacy"
        result["compatibility"]["migration_status"] = "failed"
        result["engine_evidence"]["status"] = "fail"
        result["errors"].append(str(outcome.get("reason") or "legacy fallback failed"))
        return result
    result["adapter_status"] = "SUCCESS"
    result["backend"]["selected"] = "legacy"
    result["fallback"].update({"decision": "selected", "selected_backend": "legacy"})
    result["compatibility"]["migration_status"] = "legacy_fallback"
    result["engine_evidence"]["status"] = "pass"
    return result


def _preflight_failure(request: Mapping[str, Any], routing: Mapping[str, Any]) -> tuple[str, str, str] | None:
    if routing["mapping_class"] == "C":
        return ("CAPABILITY_UNSUPPORTED", "TYPE_UNSUPPORTED", "Archify does not support this diagram type")
    if routing["mapping_class"] == "B" and request["backend_policy"]["semantic_loss"] == "reject":
        return (
            "CAPABILITY_UNSUPPORTED",
            "SEMANTIC_LOSS_REJECTED",
            "the request rejects the declared type-mapping semantic loss",
        )
    if request["source"]["format"] == "legacy_diagram_spec_1_0":
        return (
            "CAPABILITY_UNSUPPORTED",
            "CAPABILITY_UNSUPPORTED",
            "legacy DiagramSpec requires the explicit compatibility backend; it is not Archify Typed IR",
        )
    if request["output"]["quality"] == "legacy_basic":
        return (
            "CAPABILITY_UNSUPPORTED",
            "CAPABILITY_UNSUPPORTED",
            "Archify supports standard/showcase quality; legacy_basic is compatibility-only",
        )
    if request.get("repository") is not None and routing["engine_type"] != "architecture":
        return (
            "CAPABILITY_UNSUPPORTED",
            "CAPABILITY_UNSUPPORTED",
            "repo-root evidence is supported for architecture only",
        )
    return None


def _probe_requirements(request: Mapping[str, Any], routing: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    operation = request["operation"]
    commands = (
        ["validate"]
        if operation == "validate"
        else ["validate", "deliver"]
        if operation in {"deliver", "patch"}
        else ["compare"]
    )
    if request["output"]["visual_check"] == "required":
        commands.append("visual-check")
    if isinstance(request["output"].get("export"), dict):
        commands.append("export")
    engine_type = routing.get("engine_type")
    return commands, [str(engine_type)] if engine_type else []


def _successful_probe_observations_error(value: Any) -> str | None:
    if not isinstance(value, list) or len(value) != 2:
        return "AVAILABLE probe must contain exactly one help and one doctor observation"
    required_fields = {
        "phase",
        "argv",
        "returncode",
        "timed_out",
        "termination_reason",
        "launch_error",
        "stdout_sha256",
        "stderr_sha256",
        "stdout_bytes",
        "stderr_bytes",
        "stdout_truncated",
        "stderr_truncated",
        "stderr_summary",
        "receipt_error",
        "duration_ms",
    }
    observations: dict[str, Mapping[str, Any]] = {}
    empty_sha256 = _sha256_bytes(b"")
    for index, observation in enumerate(value):
        if not isinstance(observation, dict):
            return f"AVAILABLE probe observation[{index}] must be an object"
        missing = sorted(required_fields - set(observation))
        if missing:
            return f"AVAILABLE probe observation[{index}] is missing fields: {', '.join(missing)}"
        phase = observation.get("phase")
        if phase not in {"help", "doctor"} or phase in observations:
            return "AVAILABLE probe observations must identify unique help and doctor phases"
        argv = observation.get("argv")
        if not isinstance(argv, list) or not argv or any(
            not isinstance(item, str) or not item for item in argv
        ):
            return f"AVAILABLE probe {phase} observation has invalid argv evidence"
        if observation.get("returncode") != 0 or isinstance(observation.get("returncode"), bool):
            return f"AVAILABLE probe {phase} observation did not return exit code 0"
        if observation.get("timed_out") is not False:
            return f"AVAILABLE probe {phase} observation timed out"
        if observation.get("stdout_truncated") is not False or observation.get("stderr_truncated") is not False:
            return f"AVAILABLE probe {phase} observation contains truncated output"
        if observation.get("launch_error") is not None:
            return f"AVAILABLE probe {phase} observation contains a launch error"
        if observation.get("receipt_error") is not None:
            return f"AVAILABLE probe {phase} observation contains a receipt error"
        if observation.get("termination_reason") != "completed":
            return f"AVAILABLE probe {phase} observation did not complete its process boundary"
        duration_ms = observation.get("duration_ms")
        if not isinstance(duration_ms, int) or isinstance(duration_ms, bool) or duration_ms < 0:
            return f"AVAILABLE probe {phase} observation has invalid duration evidence"
        stderr_summary = observation.get("stderr_summary")
        if not isinstance(stderr_summary, str) or len(stderr_summary) > MAX_STDERR_SUMMARY_CHARS:
            return f"AVAILABLE probe {phase} observation has invalid stderr summary evidence"
        for stream in ("stdout", "stderr"):
            byte_count = observation.get(f"{stream}_bytes")
            digest = observation.get(f"{stream}_sha256")
            if not isinstance(byte_count, int) or isinstance(byte_count, bool) or byte_count < 0:
                return f"AVAILABLE probe {phase} observation has invalid {stream} byte evidence"
            if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
                return f"AVAILABLE probe {phase} observation has invalid {stream} digest evidence"
            if (byte_count == 0) != (digest == empty_sha256):
                return f"AVAILABLE probe {phase} observation has inconsistent {stream} identity evidence"
        observations[str(phase)] = observation
    if set(observations) != {"help", "doctor"}:
        return "AVAILABLE probe must bind both help and doctor observations"
    help_argv = observations["help"]["argv"]
    doctor_argv = observations["doctor"]["argv"]
    if help_argv[-1] != "--help" or doctor_argv[-1] != "doctor":
        return "AVAILABLE probe observation argv does not bind help and doctor commands"
    if help_argv[:-1] != doctor_argv[:-1]:
        return "AVAILABLE probe observations do not bind the same Archify launcher"
    if observations["help"]["stdout_bytes"] <= 0:
        return "AVAILABLE probe help observation contains no capability output"
    return None


def _probe_contract_error(probe: Any, commands: Sequence[str], types: Sequence[str]) -> str | None:
    if not isinstance(probe, dict):
        return "Archify probe returned a non-object"
    status = probe.get("status")
    if status not in {"AVAILABLE", "UNAVAILABLE", "VERSION_UNSUPPORTED", "CAPABILITY_UNSUPPORTED"}:
        return "Archify probe returned an unknown status"
    if status != "AVAILABLE":
        if probe.get("available") is not False:
            return f"{status} probe is missing available=false"
        if not _nonempty_string(probe.get("reason")):
            return f"{status} probe is missing a reason"
        if not isinstance(probe.get("observations"), list):
            return f"{status} probe is missing observations"
        version = probe.get("version")
        if version is not None and not isinstance(version, str):
            return f"{status} probe has an invalid version"
        return None
    capabilities = probe.get("capabilities")
    observed_commands = capabilities.get("commands") if isinstance(capabilities, dict) else None
    observed_types = capabilities.get("types") if isinstance(capabilities, dict) else None
    if probe.get("available") is not True:
        return "AVAILABLE probe is missing available=true"
    if not _nonempty_string(probe.get("version")):
        return "AVAILABLE probe is missing a supported version"
    if probe.get("version_source") not in {"configured", "package_metadata"}:
        return "AVAILABLE probe has no trusted version source"
    observation_error = _successful_probe_observations_error(probe.get("observations"))
    if observation_error:
        return observation_error
    if not isinstance(observed_commands, list) or not set(commands) <= {str(item) for item in observed_commands}:
        return "AVAILABLE probe does not prove all required commands"
    if not isinstance(observed_types, list) or not set(types) <= {str(item) for item in observed_types}:
        return "AVAILABLE probe does not prove all required types"
    return None


def _call_adapter(call: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        value = call(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001
        return {"status": "INVOCATION_FAILED", "reason": f"adapter invocation raised: {exc}"}
    return value if isinstance(value, dict) else {"status": "INVOCATION_FAILED", "reason": "adapter returned a non-object"}


def _success_outcome_error(outcome: Mapping[str, Any], phase_name: str, expected_artifact: str | Path | None) -> str | None:
    if outcome.get("status") != "SUCCESS":
        return None
    phase = outcome.get("phase")
    if not isinstance(phase, dict) or phase.get("status") != "pass" or phase.get("returncode") != 0:
        return f"{phase_name} SUCCESS is missing a passing process phase"
    if phase.get("timed_out") is not False or phase.get("launch_error") is not None or phase.get("receipt_error") is not None:
        return f"{phase_name} SUCCESS contains timeout, launch, or receipt error evidence"
    if phase.get("stdout_truncated") is not False or phase.get("stderr_truncated") is not False:
        return f"{phase_name} SUCCESS contains truncated process evidence"
    if phase.get("termination_reason") != "completed":
        return f"{phase_name} SUCCESS did not complete its process boundary"
    if not isinstance(phase.get("argv"), list) or not phase["argv"]:
        return f"{phase_name} SUCCESS is missing argv evidence"
    stdout_sha = phase.get("stdout_sha256")
    stderr_sha = phase.get("stderr_sha256")
    if not isinstance(stdout_sha, str) or re.fullmatch(r"[0-9a-f]{64}", stdout_sha) is None:
        return f"{phase_name} SUCCESS has an invalid stdout digest"
    if not isinstance(stderr_sha, str) or re.fullmatch(r"[0-9a-f]{64}", stderr_sha) is None:
        return f"{phase_name} SUCCESS has an invalid stderr digest"
    receipt = phase.get("receipt")
    if not isinstance(receipt, dict) or receipt.get("valid") is not True or receipt.get("ok") is not True:
        return f"{phase_name} SUCCESS is missing a valid ok receipt"
    if receipt.get("schema_version") != 1 or receipt.get("sha256") != stdout_sha:
        return f"{phase_name} SUCCESS receipt schema or digest does not match stdout"
    if receipt.get("command") != phase_name:
        return f"{phase_name} SUCCESS receipt command does not match"
    raw = receipt.get("raw")
    if not isinstance(raw, dict):
        return f"{phase_name} SUCCESS is missing the opaque raw receipt"
    artifacts = outcome.get("artifacts")
    if not isinstance(artifacts, list):
        return f"{phase_name} SUCCESS is missing artifacts"
    for item in artifacts:
        if not isinstance(item, dict) or not _nonempty_string(item.get("path")):
            return f"{phase_name} SUCCESS contains malformed artifact evidence"
        path = Path(item["path"]).resolve()
        if not _identity_matches(path, item):
            return f"{phase_name} SUCCESS artifact identity does not match current bytes"
    if phase_name == "validate" and artifacts:
        return "validate SUCCESS must not claim generated artifacts"
    if expected_artifact is None:
        return None
    expected = Path(expected_artifact).resolve()
    matching = [item for item in artifacts if isinstance(item, dict) and _nonempty_string(item.get("path")) and Path(item["path"]).resolve() == expected]
    if not matching:
        return f"{phase_name} SUCCESS does not bind the requested artifact"
    if phase_name == "visual-check":
        roles = {str(item.get("role")) for item in artifacts if isinstance(item, dict)}
        if outcome.get("visual_review_status") != "pending":
            return "visual-check SUCCESS must retain visual review pending"
        if "visual_receipt" not in roles:
            return "visual-check SUCCESS is missing its receipt sidecar"
        if not ({"visual_contactSheet", "visual_contact_sheet"} & roles):
            return "visual-check SUCCESS is missing its contact sheet"
        if not any(role.startswith("visual_screenshot_") for role in roles):
            return "visual-check SUCCESS is missing screenshots"
    return None


def _execute_archify(
    result: dict[str, Any], request: Mapping[str, Any], routing: Mapping[str, Any], adapter: ArchifyAdapter
) -> dict[str, Any]:
    engine_type = str(routing["engine_type"])
    source = request["source"]["path"]
    output = request["output"]
    quality = output["quality"]
    repo_root = request.get("repository", {}).get("root") if isinstance(request.get("repository"), dict) else None

    def run_phase(
        name: str,
        call: Any,
        *args: Any,
        expected_artifact: str | Path | None = None,
        **kwargs: Any,
    ) -> dict[str, Any] | None:
        outcome = _call_adapter(call, *args, **kwargs)
        _append_outcome(result, outcome, name, "archify")
        contract_error = _success_outcome_error(outcome, name, expected_artifact)
        if contract_error:
            _finish_failure(result, "INVOCATION_FAILED", contract_error)
            return None
        if outcome.get("status") != "SUCCESS":
            _finish_failure(result, str(outcome.get("status") or "INVOCATION_FAILED"), str(outcome.get("reason") or f"{name} failed"))
            return None
        return outcome

    def run_requested_export() -> bool:
        export_request = output.get("export")
        if not isinstance(export_request, dict):
            return True
        outcome = run_phase(
            "export",
            adapter.export,
            output["artifact_path"],
            export_request["svg_path"],
            export_request["png_path"],
            theme=export_request["theme"],
            expected_artifact=export_request["svg_path"],
        )
        if outcome is None:
            return False
        expected = {
            "diagram_svg": Path(export_request["svg_path"]).resolve(),
            "diagram_png": Path(export_request["png_path"]).resolve(),
        }
        artifacts = outcome.get("artifacts")
        actual = {
            str(item.get("role")): Path(str(item.get("path"))).resolve()
            for item in artifacts or []
            if isinstance(item, dict) and _nonempty_string(item.get("path"))
        }
        if actual != expected:
            _finish_failure(result, "INVOCATION_FAILED", "export SUCCESS did not bind exactly the requested SVG and PNG")
            return False
        return True

    operation = request["operation"]
    if operation == "validate":
        if run_phase("validate", adapter.validate, engine_type, source, quality=quality, repo_root=repo_root) is None:
            return result
    elif operation == "deliver":
        if run_phase("validate", adapter.validate, engine_type, source, quality=quality, repo_root=repo_root) is None:
            return result
        if run_phase(
            "deliver",
            adapter.deliver,
            engine_type,
            source,
            output["artifact_path"],
            quality=quality,
            repo_root=repo_root,
            expected_artifact=output["artifact_path"],
        ) is None:
            return result
        if not run_requested_export():
            return result
        if output["visual_check"] == "required":
            if run_phase(
                "visual-check", adapter.visual_check, output["artifact_path"], expected_artifact=output["artifact_path"]
            ) is None:
                return result
            result["engine_evidence"]["visual_review_status"] = "pending"
    elif operation == "compare":
        # Contract: baseline is the base snapshot and source is the head snapshot.
        if run_phase(
            "compare",
            adapter.compare,
            request["baseline"]["path"],
            source,
            output["artifact_path"],
            quality=quality,
            repo_root=repo_root,
            expected_artifact=output["artifact_path"],
        ) is None:
            return result
        if not run_requested_export():
            return result
        if output["visual_check"] == "required":
            if run_phase(
                "visual-check", adapter.visual_check, output["artifact_path"], expected_artifact=output["artifact_path"]
            ) is None:
                return result
            result["engine_evidence"]["visual_review_status"] = "pending"
    else:
        patch_path = request["patch"]["path"]
        patched_source = Path(output["patched_source_path"]).resolve()
        try:
            summary = apply_stable_id_patch(source, patch_path, patched_source)
            phase = _synthetic_phase(
                "patch",
                "pass",
                summary,
                receipt_schema=PATCH_RESULT_SCHEMA_VERSION,
            )
            patch_outcome = {
                "status": "SUCCESS",
                "phase": phase,
                "artifacts": [
                    {
                        "role": "patched_source",
                        "media_type": "application/json",
                        **summary["output"],
                    }
                ],
                "diagnostics": [],
            }
            _append_outcome(result, patch_outcome, "patch", "adapter")
        except Exception as exc:  # noqa: BLE001
            reason = f"stable-ID patch failed: {exc}"
            patch_outcome = {
                "status": "PATCH_FAILED",
                "reason": reason,
                "phase": _synthetic_phase(
                    "patch",
                    "fail",
                    {
                        "result_schema_version": PATCH_RESULT_SCHEMA_VERSION,
                        "patch_schema_version": PATCH_SCHEMA_VERSION,
                        "error": reason,
                    },
                    reason,
                    receipt_schema=PATCH_RESULT_SCHEMA_VERSION,
                ),
                "diagnostics": [{"code": "patch/failed", "severity": "error", "message": reason}],
                "artifacts": [],
            }
            _append_outcome(result, patch_outcome, "patch", "adapter")
            return _finish_failure(result, "PATCH_FAILED", reason)
        expected_patch_identity = summary["output"]
        if not _identity_matches(patched_source, expected_patch_identity):
            reason = "patched source identity changed before Archify validation"
            result["engine_evidence"]["diagnostics"].append(
                _normalize_diagnostic({"code": "patch/identity-changed", "severity": "error", "message": reason}, "adapter", "patch")
            )
            return _finish_failure(result, "PATCH_FAILED", reason)
        if run_phase("validate", adapter.validate, engine_type, patched_source, quality=quality, repo_root=repo_root) is None:
            return result
        if not _identity_matches(patched_source, expected_patch_identity):
            reason = "patched source identity changed during Archify validation"
            result["engine_evidence"]["diagnostics"].append(
                _normalize_diagnostic({"code": "patch/identity-changed", "severity": "error", "message": reason}, "adapter", "validate")
            )
            return _finish_failure(result, "INVOCATION_FAILED", reason)
        if run_phase(
            "deliver",
            adapter.deliver,
            engine_type,
            patched_source,
            output["artifact_path"],
            quality=quality,
            repo_root=repo_root,
            expected_artifact=output["artifact_path"],
        ) is None:
            return result
        if not _identity_matches(patched_source, expected_patch_identity):
            reason = "patched source identity changed during Archify delivery"
            result["engine_evidence"]["diagnostics"].append(
                _normalize_diagnostic({"code": "patch/identity-changed", "severity": "error", "message": reason}, "adapter", "deliver")
            )
            return _finish_failure(result, "INVOCATION_FAILED", reason)
        if not run_requested_export():
            return result
        if not _identity_matches(patched_source, expected_patch_identity):
            reason = "patched source identity changed during Archify export"
            result["engine_evidence"]["diagnostics"].append(
                _normalize_diagnostic(
                    {"code": "patch/identity-changed", "severity": "error", "message": reason},
                    "adapter",
                    "export",
                )
            )
            return _finish_failure(result, "INVOCATION_FAILED", reason)
        if output["visual_check"] == "required":
            if run_phase(
                "visual-check", adapter.visual_check, output["artifact_path"], expected_artifact=output["artifact_path"]
            ) is None:
                return result
            result["engine_evidence"]["visual_review_status"] = "pending"
        if not _identity_matches(patched_source, expected_patch_identity):
            reason = "patched source identity changed before final evidence normalization"
            result["engine_evidence"]["diagnostics"].append(
                _normalize_diagnostic({"code": "patch/identity-changed", "severity": "error", "message": reason}, "adapter", "patch")
            )
            return _finish_failure(result, "INVOCATION_FAILED", reason)

    result["adapter_status"] = "SUCCESS"
    result["engine_evidence"]["status"] = "pass"
    result["fallback"] = {"decision": "not_needed", "reason_code": None, "original_status": None, "selected_backend": None}
    return result


def execute_diagram_request(
    request: Any,
    *,
    config: ArchifyConfig | None = None,
    adapter: ArchifyAdapter | None = None,
    legacy_backend: LegacyDiagramBackend | None = None,
) -> dict[str, Any]:
    """Validate, route, execute, and normalize one DiagramRequest."""

    request_errors = validate_diagram_request(request)
    if request_errors:
        return _invalid_result(request, request_errors)
    assert isinstance(request, dict)
    routing = route_diagram_type(
        request["diagram_type"],
        request["operation"],
        request["output"]["visual_check"],
        request["output"]["quality"],
        isinstance(request["output"].get("export"), dict),
    )
    result = _base_result(request, routing)
    legacy = legacy_backend or LegacyDiagramBackend()

    failure = _preflight_failure(request, routing)
    if failure is not None:
        status, reason_code, reason = failure
        return _legacy_fallback(result, request, status, reason_code, reason, legacy)

    engine = adapter or ArchifyAdapter(config)
    commands, types = _probe_requirements(request, routing)
    try:
        probe = engine.probe(required_commands=commands, required_types=types)
    except Exception as exc:  # noqa: BLE001
        return _finish_failure(result, "INVOCATION_FAILED", f"Archify probe raised: {exc}")
    contract_error = _probe_contract_error(probe, commands, types)
    if contract_error:
        return _finish_failure(result, "INVOCATION_FAILED", contract_error)
    assert isinstance(probe, dict)
    _probe_phases(result, probe)
    probe_status = str(probe.get("status") or "UNAVAILABLE")
    result["backend"].update(
        {
            "availability_status": probe_status if probe_status in {"AVAILABLE", "UNAVAILABLE", "VERSION_UNSUPPORTED", "CAPABILITY_UNSUPPORTED"} else "UNAVAILABLE",
            "version": str(probe["version"]) if probe.get("version") is not None else None,
            "capability_source": _capability_source(probe.get("version_source")),
        }
    )
    if probe_status != "AVAILABLE":
        status = probe_status if probe_status in {"UNAVAILABLE", "VERSION_UNSUPPORTED", "CAPABILITY_UNSUPPORTED"} else "UNAVAILABLE"
        reason_code = {
            "UNAVAILABLE": "ENGINE_UNAVAILABLE",
            "VERSION_UNSUPPORTED": "VERSION_UNSUPPORTED",
            "CAPABILITY_UNSUPPORTED": "CAPABILITY_UNSUPPORTED",
        }[status]
        return _legacy_fallback(
            result,
            request,
            status,
            reason_code,
            str(probe.get("reason") or "Archify preflight failed"),
            legacy,
        )

    result["backend"]["selected"] = "archify"
    result["backend"]["availability_status"] = "AVAILABLE"
    return _execute_archify(result, request, routing, engine)


def _write_result(path: Path, result: Mapping[str, Any]) -> None:
    rendered = _stable_json(result)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent), delete=False) as handle:
            handle.write(rendered)
            temporary = Path(handle.name)
        temporary.replace(path)
        temporary = None
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _paths_alias(left: Path, right: Path) -> bool:
    if left.expanduser().resolve() == right.expanduser().resolve():
        return True
    try:
        return left.exists() and right.exists() and os.path.samefile(left, right)
    except OSError:
        return False


def _predicted_output_paths(request: Any) -> list[tuple[str, Path]]:
    predicted: list[tuple[str, Path]] = []
    if not isinstance(request, dict):
        return predicted
    output = request.get("output")
    if isinstance(output, dict):
        for field in ("artifact_path", "patched_source_path"):
            if _nonempty_string(output.get(field)):
                predicted.append((f"output.{field}", Path(output[field])))
        export_request = output.get("export")
        if isinstance(export_request, dict):
            for field in ("svg_path", "png_path"):
                if _nonempty_string(export_request.get(field)):
                    predicted.append((f"output.export.{field}", Path(export_request[field])))
        if request.get("operation") == "compare" and _nonempty_string(output.get("artifact_path")):
            predicted.append(("compare.receipt", Path(output["artifact_path"]).resolve().with_suffix(".receipt.json")))
        if output.get("visual_check") == "required" and _nonempty_string(output.get("artifact_path")):
            artifact = Path(output["artifact_path"]).resolve()
            visual_base = artifact.with_suffix("")
            predicted.extend(
                (
                    ("visual.receipt", Path(f"{visual_base}.visual-check.json")),
                    ("visual.contact_sheet", Path(f"{visual_base}.visual-check.html")),
                )
            )
    source = request.get("source")
    if (
        request.get("operation") == "deliver"
        and isinstance(source, dict)
        and source.get("format") == "legacy_diagram_spec_1_0"
        and _nonempty_string(source.get("path"))
        and isinstance(output, dict)
        and _nonempty_string(output.get("artifact_path"))
    ):
        try:
            spec = _read_contract_json(Path(source["path"]), "legacy DiagramSpec")
        except (OSError, UnicodeError, ValueError):
            spec = None
        diagram_id = spec.get("diagram_id") if isinstance(spec, dict) else None
        if LegacyDiagramBackend._safe_diagram_id(diagram_id):
            parent = Path(output["artifact_path"]).resolve().parent
            for role, path in LegacyDiagramBackend._delivery_targets(parent, str(diagram_id)).items():
                predicted.append((f"legacy.{role}", path))
    return predicted


def _request_output_alias_error(request_path: Path, request: Any) -> str | None:
    for label, candidate in _predicted_output_paths(request):
        if _paths_alias(request_path, candidate):
            return f"{label} must not alias --request"
    if isinstance(request, dict):
        output = request.get("output")
        if isinstance(output, dict) and output.get("visual_check") == "required" and _nonempty_string(output.get("artifact_path")):
            if Path(output["artifact_path"]).resolve().parent == request_path.resolve().parent:
                return "visual-check artifact directory must be isolated from --request directory"
    return None


def _result_alias_error(
    request_path: Path,
    result_path: Path,
    request: Any,
    normalized_result: Mapping[str, Any] | None = None,
) -> str | None:
    candidates: list[tuple[str, Path]] = [("request", request_path)]
    if isinstance(request, dict):
        output = request.get("output")
        if (
            isinstance(output, dict)
            and output.get("visual_check") == "required"
            and _nonempty_string(output.get("artifact_path"))
            and result_path.resolve().parent == Path(output["artifact_path"]).resolve().parent
        ):
            return "visual-check artifact directory must be isolated from --result directory"
        for field in ("source", "baseline", "patch"):
            value = request.get(field)
            if isinstance(value, dict) and _nonempty_string(value.get("path")):
                candidates.append((field, Path(value["path"])))
        candidates.extend(_predicted_output_paths(request))
    if isinstance(normalized_result, dict):
        evidence = normalized_result.get("engine_evidence")
        artifacts = evidence.get("artifacts") if isinstance(evidence, dict) else None
        if isinstance(artifacts, list):
            for index, artifact in enumerate(artifacts):
                if isinstance(artifact, dict) and _nonempty_string(artifact.get("path")):
                    candidates.append((f"engine_evidence.artifacts[{index}]", Path(artifact["path"])))
    for label, candidate in candidates:
        if _paths_alias(result_path, candidate):
            return f"--result must not alias {label}"
    return None


def _evidence_input_alias_error(
    request_path: Path,
    request: Any,
    normalized_result: Mapping[str, Any],
) -> str | None:
    protected: list[tuple[str, Path]] = [("request", request_path)]
    if isinstance(request, dict):
        for field in ("source", "baseline", "patch"):
            value = request.get(field)
            if isinstance(value, dict) and _nonempty_string(value.get("path")):
                protected.append((field, Path(value["path"])))
    evidence = normalized_result.get("engine_evidence")
    artifacts = evidence.get("artifacts") if isinstance(evidence, dict) else None
    if not isinstance(artifacts, list):
        return None
    for index, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict) or not _nonempty_string(artifact.get("path")):
            continue
        artifact_path = Path(artifact["path"])
        for label, protected_path in protected:
            if _paths_alias(artifact_path, protected_path):
                return f"engine_evidence.artifacts[{index}] aliases protected {label} input"
    return None


def _mark_result_output_failure(result: dict[str, Any], reason: str) -> dict[str, Any]:
    previous_status = result.get("adapter_status")
    result["adapter_status"] = "INVOCATION_FAILED"
    result["fallback"] = {
        "decision": "ineligible",
        "reason_code": None,
        "original_status": previous_status if previous_status in ADAPTER_STATUSES else "INVOCATION_FAILED",
        "selected_backend": None,
    }
    result["errors"].append(reason)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the internal MouseSkill Diagram Capability facade")
    parser.add_argument("--request", required=True, help="DiagramRequest v1 JSON path")
    parser.add_argument("--result", help="Optional DiagramResult v1 JSON output path")
    parser.add_argument("--archify-bin")
    parser.add_argument("--archify-root")
    parser.add_argument("--archify-version")
    parser.add_argument("--node-executable")
    parser.add_argument("--temp-root")
    parser.add_argument("--cwd")
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    args = parser.parse_args(argv)
    result_write_blocked = False
    try:
        request_path = Path(args.request).resolve()
        request = _read_contract_json(request_path, "DiagramRequest")
    except (OSError, UnicodeError, ValueError) as exc:
        request = {}
        alias_error = None
        if args.result and _paths_alias(Path(args.result).resolve(), Path(args.request).resolve()):
            alias_error = "--result must not alias request"
            result_write_blocked = True
        result = _invalid_result(request, [alias_error or f"could not read DiagramRequest: {exc}"])
    else:
        result_path = Path(args.result).resolve() if args.result else None
        alias_error = _request_output_alias_error(request_path, request)
        if alias_error is None and result_path is not None:
            alias_error = _result_alias_error(request_path, result_path, request)
        if alias_error:
            result = _invalid_result(request, [alias_error])
            result_write_blocked = True
        else:
            config = ArchifyConfig(
                executable=args.archify_bin,
                root=args.archify_root,
                version=args.archify_version,
                node_executable=args.node_executable,
                temp_root=args.temp_root,
                cwd=args.cwd,
                timeout_seconds=args.timeout_seconds,
            )
            result = execute_diagram_request(request, config=config)
            evidence_alias_error = _evidence_input_alias_error(request_path, request, result)
            if evidence_alias_error:
                result = _mark_result_output_failure(result, evidence_alias_error)
    if args.result and not result_write_blocked:
        result_path = Path(args.result).resolve()
        alias_error = _result_alias_error(Path(args.request).resolve(), result_path, request, result)
        if alias_error:
            result = _mark_result_output_failure(result, alias_error)
        else:
            try:
                _write_result(result_path, result)
            except OSError as exc:
                result = _mark_result_output_failure(result, f"could not write --result: {exc}")
    print(_stable_json(result), end="")
    return 0 if result["adapter_status"] == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
