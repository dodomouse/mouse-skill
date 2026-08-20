#!/usr/bin/env python3
"""Opt-in, evidence-bearing E2E matrix for the independent Archify CLI.

The runner reads SHA-pinned public examples as immutable upstream provenance
and materializes a fixed medium-production matrix in an isolated D-run
workspace.  A recipe may append deterministic, test-only array members to a
public example; this is fixture construction, never a production IR converter.
The runner invokes the MouseSkill Diagram Capability facade and verifies the
public process/receipt/artifact boundary.  It never imports Archify internals,
edits the Archify repository, or treats automated visual-check evidence as
human review.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
from types import MappingProxyType
from typing import Any, Mapping, Sequence
import xml.etree.ElementTree as ET


RUNNER = Path(__file__).resolve()
MODULE_ROOT = RUNNER.parents[1]
FACADE = MODULE_ROOT / "scripts" / "diagram_capability.py"
ADAPTER = MODULE_ROOT / "adapters" / "archify_adapter.py"
SEMANTIC_PATCH = MODULE_ROOT / "compatibility" / "semantic_patch.py"
REQUEST_SCHEMA = MODULE_ROOT / "templates" / "diagram-request.schema.json"
RESULT_SCHEMA = MODULE_ROOT / "templates" / "diagram-result.schema.json"
PATCH_SCHEMA = MODULE_ROOT / "templates" / "stable-id-patch.schema.json"
MATRIX_SPEC = RUNNER.parent / "fixtures" / "archify_e2e_matrix.json"

REQUEST_SCHEMA_VERSION = "wuyong-diagram-request/v1"
PATCH_SCHEMA_VERSION = "wuyong-stable-id-patch/v1"
PATCH_RESULT_SCHEMA_VERSION = "wuyong-stable-id-patch-result/v1"
EVIDENCE_SCHEMA_VERSION = "wuyong-archify-e2e-evidence/v3"
VISUAL_MANIFEST_SCHEMA_VERSION = "wuyong-archify-visual-bundle/v2"
REVIEW_MANIFEST_SCHEMA_VERSION = "wuyong-archify-visual-review-manifest/v2"
MAX_JSON_BYTES = 16 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
REQUIRED_CHECKS = {
    "single_svg",
    "finite_svg",
    "orthogonal_arrows",
    "label_route_clearance",
    "relationship_crossings",
    "relationship_corridors",
    "container_border_runs",
    "route_rhythm",
    "legend_clearance",
}
REQUIRED_OBJECTIVE_CHECKS = {
    "semantic-inventory",
    "valid-svg",
    "node-bounds",
    "node-overlaps",
    "text-clip-overflow",
    "edge-crosses-unrelated-node",
    "arrowheads-present",
    "canvas-utilization",
    "minimum-font-size",
    "critical-labels-visible",
}
DELIVER_TYPES = {"architecture", "workflow", "sequence", "dataflow", "lifecycle"}
SEMANTIC_COLLECTIONS = {
    "architecture": "components",
    "workflow": "nodes",
    "sequence": "participants",
    "dataflow": "nodes",
    "lifecycle": "states",
}
RELATIONSHIP_COLLECTIONS = {
    "architecture": "connections",
    "workflow": "edges",
    "sequence": "messages",
    "dataflow": "flows",
    "lifecycle": "transitions",
}
PRODUCTION_COMPLEXITY_FLOORS: Mapping[str, Mapping[str, int]] = MappingProxyType(
    {
        "architecture": MappingProxyType({"components": 12, "boundaries": 3, "connections": 15}),
        "workflow": MappingProxyType({"nodes": 10, "lanes": 3, "edges": 12}),
        "sequence": MappingProxyType({"participants": 5, "messages": 12}),
        "dataflow": MappingProxyType({"nodes": 10, "stages": 4, "flows": 14}),
        "lifecycle": MappingProxyType({"states": 8, "lanes": 3, "transitions": 10}),
    }
)
ADDITION_COLLECTIONS = {
    "architecture": "connections",
    "workflow": "edges",
    "sequence": "messages",
    "dataflow": "flows",
    "lifecycle": "transitions",
}
VISUAL_VIEWPORTS = {(1440, 900), (1600, 1000), (1920, 1080), (2048, 1320)}
CAPTURE_MATRIX = {
    (1440, 900, "light"),
    (1440, 900, "dark"),
    (2048, 1320, "light"),
    (2048, 1320, "dark"),
}


class RunnerError(RuntimeError):
    """Environment or contract error that prevents trustworthy evidence."""


@dataclass(frozen=True)
class CaseSpec:
    case_id: str
    operation: str
    diagram_type: str
    source_fixture: str
    baseline_fixture: str | None = None
    patch: Mapping[str, Any] | None = None
    origin_sha256: str | None = None
    array_additions: Mapping[str, Sequence[Mapping[str, Any]]] | None = None

    @property
    def expected_phases(self) -> tuple[str, ...]:
        if self.operation == "deliver":
            return ("validate", "deliver", "export", "visual-check")
        if self.operation == "compare":
            return ("compare",)
        return ("patch", "validate", "deliver", "export", "visual-check")

    @property
    def primary_role(self) -> str:
        return "architecture_delta_html" if self.operation == "compare" else "diagram_html"


@dataclass(frozen=True)
class CaseLayout:
    case_dir: Path
    source_dir: Path
    request_dir: Path
    result_dir: Path
    patch_dir: Path
    patched_dir: Path
    artifact_dir: Path
    temp_dir: Path
    source: Path
    baseline: Path | None
    patch: Path | None
    patched_source: Path | None
    artifact: Path
    svg: Path
    png: Path
    request: Path
    result: Path


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _strict_json_loads(value: str) -> Any:
    def reject_constant(constant: str) -> Any:
        raise json.JSONDecodeError(
            f"non-finite numeric constant {constant!r} is not valid RFC JSON",
            value,
            0,
        )

    return json.loads(value, parse_constant=reject_constant)


SEMANTIC_WHITESPACE_RE = re.compile(
    "[\u0009-\u000d\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+"
)


def _semantic_text(value: Any, limit: int = 240) -> str:
    normalized = SEMANTIC_WHITESPACE_RE.sub(
        " ",
        str(value if value is not None else ""),
    ).strip(" ")
    return "".join(list(normalized)[:limit])


def _semantic_fingerprint(records: Sequence[Sequence[Any]]) -> str:
    def encode(value: Sequence[Any]) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    normalized = [
        [str(value if value is not None else "") for value in record]
        for record in records
    ]
    ordered = sorted(
        normalized,
        key=lambda record: encode(record).encode("utf-16-be", "surrogatepass"),
    )
    return _sha256_bytes(
        json.dumps(ordered, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    )


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _stat_identity(value: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        value.st_mode,
        value.st_dev,
        value.st_ino,
        value.st_size,
        value.st_mtime_ns,
    )


def _read_stable_regular_file(
    path: Path,
    *,
    maximum_bytes: int | None = None,
    trusted_windows_protected_source: bool = False,
) -> tuple[dict[str, Any], bytes, tuple[int, int, int, int, int]]:
    authored = path.lstat()
    if not stat.S_ISREG(authored.st_mode):
        raise OSError("evidence path must be a regular file")
    authored_identity = _stat_identity(authored)
    with path.open("rb") as stream:
        opened_before = os.fstat(stream.fileno())
        opened_identity = _stat_identity(opened_before)
        protected_dual_view = (
            trusted_windows_protected_source
            and platform.system() == "Windows"
            and stat.S_ISREG(opened_before.st_mode)
            and opened_before.st_ino == authored.st_ino
        )
        if not stat.S_ISREG(opened_before.st_mode) or (
            opened_identity != authored_identity and not protected_dual_view
        ):
            raise OSError("evidence path was replaced before it was opened")
        if maximum_bytes is not None and opened_before.st_size > maximum_bytes:
            raise ValueError(f"evidence file exceeds the {maximum_bytes}-byte limit")
        payload = stream.read() if maximum_bytes is None else stream.read(maximum_bytes + 1)
        opened_after = os.fstat(stream.fileno())
    final = path.lstat()
    if (
        len(payload) != opened_before.st_size
        or (maximum_bytes is not None and len(payload) > maximum_bytes)
        or _stat_identity(opened_after) != opened_identity
        or _stat_identity(final) != authored_identity
    ):
        raise OSError("evidence file changed or was replaced while it was being read")
    identity = {
        "path": str(path.resolve()),
        "bytes": len(payload),
        "sha256": _sha256_bytes(payload),
    }
    return identity, payload, _stat_identity(final)


def _file_identity(path: Path, *, trusted_windows_protected_source: bool = False) -> dict[str, Any]:
    identity, _, _ = _read_stable_regular_file(
        path,
        trusted_windows_protected_source=trusted_windows_protected_source,
    )
    return identity


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(_stable_json(value))


def _write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(value)


def _read_json(path: Path, label: str) -> Any:
    try:
        _, payload, _ = _read_stable_regular_file(path, maximum_bytes=MAX_JSON_BYTES)
        return _strict_json_loads(payload.decode("utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise RunnerError(f"{label} is not readable JSON: {exc}") from exc


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


def _sequence(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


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


def _load_case_specs(path: Path = MATRIX_SPEC) -> tuple[CaseSpec, ...]:
    payload = _read_json(path, "E2E matrix recipe")
    if not isinstance(payload, dict) or payload.get("schema_version") != "wuyong-archify-e2e-matrix/v1":
        raise RunnerError("E2E matrix recipe has an unsupported schema_version")
    rows = payload.get("cases")
    if not isinstance(rows, list):
        raise RunnerError("E2E matrix recipe cases must be an array")
    specs: list[CaseSpec] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise RunnerError(f"E2E matrix case {index} must be an object")
        allowed = {
            "case_id",
            "operation",
            "diagram_type",
            "source_fixture",
            "baseline_fixture",
            "patch",
            "origin_sha256",
            "array_additions",
        }
        if set(row) - allowed:
            raise RunnerError(f"E2E matrix case {index} contains unknown fields")
        required = ("case_id", "operation", "diagram_type", "source_fixture")
        if not all(isinstance(row.get(key), str) and row[key] for key in required):
            raise RunnerError(f"E2E matrix case {index} has incomplete identity fields")
        if "array_additions" in row and not isinstance(row.get("array_additions"), dict):
            raise RunnerError(f"E2E matrix case {index} array_additions must be an object")
        specs.append(
            CaseSpec(
                case_id=row["case_id"],
                operation=row["operation"],
                diagram_type=row["diagram_type"],
                source_fixture=row["source_fixture"],
                baseline_fixture=row.get("baseline_fixture"),
                patch=row.get("patch") if isinstance(row.get("patch"), dict) else None,
                origin_sha256=row.get("origin_sha256"),
                array_additions=(
                    row.get("array_additions") if isinstance(row.get("array_additions"), dict) else None
                ),
            )
        )
    ids = [item.case_id for item in specs]
    if len(specs) != 7 or len(set(ids)) != len(ids):
        raise RunnerError("E2E matrix must contain seven uniquely named cases")
    deliver = {item.diagram_type for item in specs if item.operation == "deliver"}
    compare = [item for item in specs if item.operation == "compare"]
    patch = [item for item in specs if item.operation == "patch"]
    if deliver != DELIVER_TYPES:
        raise RunnerError("E2E matrix must deliver architecture, workflow, sequence, dataflow, and lifecycle")
    for item in specs:
        if item.operation != "deliver":
            if item.origin_sha256 is not None or item.array_additions is not None:
                raise RunnerError(f"E2E matrix {item.case_id} may not alter compare or patch fixture semantics")
            continue
        if not isinstance(item.origin_sha256, str) or SHA256_RE.fullmatch(item.origin_sha256) is None:
            raise RunnerError(f"E2E matrix {item.case_id} must pin a lowercase public origin SHA-256")
        additions = item.array_additions or {}
        expected_collection = ADDITION_COLLECTIONS[item.diagram_type]
        if set(additions) - {expected_collection}:
            raise RunnerError(
                f"E2E matrix {item.case_id} may append only the {expected_collection} test fixture array"
            )
        for collection, rows_to_add in additions.items():
            if not isinstance(rows_to_add, list) or not rows_to_add or not all(
                isinstance(row_to_add, dict) for row_to_add in rows_to_add
            ):
                raise RunnerError(
                    f"E2E matrix {item.case_id} {collection} additions must be a non-empty object array"
                )
    if len(compare) != 1 or compare[0].diagram_type != "architecture" or not compare[0].baseline_fixture:
        raise RunnerError("E2E matrix must contain one architecture compare case")
    if len(patch) != 1 or patch[0].diagram_type != "architecture" or not patch[0].patch:
        raise RunnerError("E2E matrix must contain one architecture stable-ID patch case")
    return tuple(specs)


CASE_SPECS = _load_case_specs()


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run five deliveries, architecture compare, and stable-ID patch through the Diagram Capability"
    )
    parser.add_argument("--archify-root", default=_env("ARCHIFY_ROOT"))
    parser.add_argument("--archify-bin", default=_env("ARCHIFY_BIN"))
    parser.add_argument("--archify-version", default=_env("ARCHIFY_VERSION"))
    parser.add_argument("--node-executable", default=_env("ARCHIFY_NODE"))
    parser.add_argument("--chrome", default=_env("ARCHIFY_CHROME"))
    parser.add_argument(
        "--fixtures-root",
        default=_env("ARCHIFY_E2E_FIXTURES_ROOT"),
        help="Directory containing public Archify examples; inferred from an explicit Archify root when omitted",
    )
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
    parser.add_argument("--quality", choices=("standard", "showcase"), default="showcase")
    parser.add_argument("--timeout-seconds", type=_positive_timeout, default=180.0)
    args = parser.parse_args(argv)
    args.run_id = args.run_id or _default_run_id()
    if RUN_ID_RE.fullmatch(args.run_id) is None:
        parser.error("--run-id must use letters, digits, dot, underscore, or hyphen (maximum 80 characters)")
    return args


def _load_validators() -> tuple[dict[str, Any], dict[str, Mapping[str, Any]]]:
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise RunnerError("the opt-in E2E runner requires the Python 'jsonschema' package") from exc
    paths = {"request": REQUEST_SCHEMA, "result": RESULT_SCHEMA, "patch": PATCH_SCHEMA}
    validators: dict[str, Any] = {}
    schemas: dict[str, Mapping[str, Any]] = {}
    for name, path in paths.items():
        schema = _read_json(path, f"Diagram {name} schema")
        if not isinstance(schema, dict):
            raise RunnerError(f"Diagram {name} schema must be a JSON object")
        try:
            Draft202012Validator.check_schema(schema)
        except Exception as exc:
            raise RunnerError(f"Diagram {name} schema is invalid: {exc}") from exc
        schemas[name] = schema
        validators[name] = Draft202012Validator(schema)
    return validators, schemas


def _schema_errors(validator: Any, value: Any) -> list[str]:
    rendered: list[str] = []
    for error in sorted(validator.iter_errors(value), key=lambda item: list(item.absolute_path)):
        location = "$"
        for part in error.absolute_path:
            location += f"[{part}]" if isinstance(part, int) else f".{part}"
        rendered.append(f"{location}: {error.message}")
    return rendered


def _check(checks: list[dict[str, Any]], errors: list[str], check_id: str, condition: bool, detail: str) -> None:
    check: dict[str, Any] = {"id": check_id, "status": "pass" if condition else "fail"}
    if not condition:
        check["detail"] = detail
        errors.append(f"{check_id}: {detail}")
    checks.append(check)


def _create_layout(spec: CaseSpec, run_dir: Path, run_temp: Path) -> CaseLayout:
    case_dir = run_dir / spec.case_id
    temp_dir = run_temp / spec.case_id
    case_dir.mkdir(parents=True, exist_ok=False)
    temp_dir.mkdir(parents=True, exist_ok=False)
    directories = {
        "source": case_dir / "sources",
        "request": case_dir / "requests",
        "result": case_dir / "results",
        "patch": case_dir / "patches",
        "patched": case_dir / "patched",
        "artifact": case_dir / "artifacts",
    }
    for directory in directories.values():
        directory.mkdir(exist_ok=False)
    baseline = directories["source"] / "baseline.json" if spec.operation == "compare" else None
    patch_path = directories["patch"] / "stable-id-patch.json" if spec.operation == "patch" else None
    patched = directories["patched"] / "patched-source.json" if spec.operation == "patch" else None
    artifact_name = "architecture-delta.html" if spec.operation == "compare" else f"{spec.case_id}.html"
    return CaseLayout(
        case_dir=case_dir,
        source_dir=directories["source"],
        request_dir=directories["request"],
        result_dir=directories["result"],
        patch_dir=directories["patch"],
        patched_dir=directories["patched"],
        artifact_dir=directories["artifact"],
        temp_dir=temp_dir,
        source=directories["source"] / ("head.json" if spec.operation == "compare" else "source.json"),
        baseline=baseline,
        patch=patch_path,
        patched_source=patched,
        artifact=directories["artifact"] / artifact_name,
        svg=directories["artifact"] / artifact_name.replace(".html", ".svg"),
        png=directories["artifact"] / artifact_name.replace(".html", ".png"),
        request=directories["request"] / "diagram-request.json",
        result=directories["result"] / "diagram-result.json",
    )


def _materialize_fixture(
    fixtures_root: Path,
    fixture_name: str,
    destination: Path,
    diagram_type: str,
    quality: str,
    expected_origin_sha256: str | None = None,
    array_additions: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    if Path(fixture_name).name != fixture_name:
        raise RunnerError(f"public fixture name is not a basename: {fixture_name}")
    origin = (fixtures_root / fixture_name).resolve()
    if origin.parent != fixtures_root.resolve() or not origin.is_file() or origin.is_symlink():
        raise RunnerError(f"public Archify fixture is missing or unsafe: {fixture_name}")
    origin_identity = _file_identity(origin)
    if expected_origin_sha256 is not None and origin_identity["sha256"] != expected_origin_sha256:
        raise RunnerError(
            f"public Archify fixture {fixture_name} SHA-256 drifted: "
            f"expected {expected_origin_sha256}, got {origin_identity['sha256']}"
        )
    value = _read_json(origin, f"public Archify fixture {fixture_name}")
    if not isinstance(value, dict) or value.get("schema_version") != 1 or value.get("diagram_type") != diagram_type:
        raise RunnerError(f"public Archify fixture {fixture_name} is not {diagram_type} Typed Source v1")
    candidate = _strict_json_loads(json.dumps(value, allow_nan=False))
    for collection, additions in (array_additions or {}).items():
        target = candidate.get(collection)
        if not isinstance(target, list) or not isinstance(additions, list) or not additions or not all(
            isinstance(addition, dict) for addition in additions
        ):
            raise RunnerError(f"test-only {collection} additions for {fixture_name} are not appendable objects")
        target.extend(_strict_json_loads(json.dumps(additions, allow_nan=False)))
    meta = candidate.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        candidate["meta"] = meta
    meta["quality_profile"] = quality
    _write_json(destination, candidate)
    return origin_identity, _file_identity(destination), candidate


def _enforce_production_complexity(diagram_type: str, value: Mapping[str, Any]) -> dict[str, Any]:
    floors = PRODUCTION_COMPLEXITY_FLOORS.get(diagram_type)
    if floors is None:
        raise RunnerError(f"no production complexity floor is defined for {diagram_type}")
    counts: dict[str, int] = {}
    failures: list[str] = []
    for collection, minimum in floors.items():
        rows = value.get(collection)
        count = len(rows) if isinstance(rows, list) else 0
        counts[collection] = count
        if count < minimum:
            failures.append(f"{collection}={count} (minimum {minimum})")
    if failures:
        raise RunnerError(f"{diagram_type} fixture is below the frozen production floor: {', '.join(failures)}")
    return {
        "profile": "medium_production",
        "status": "pass",
        "counts": counts,
        "floors": dict(floors),
    }


def _build_request(spec: CaseSpec, layout: CaseLayout, quality: str) -> dict[str, Any]:
    request: dict[str, Any] = {
        "schema_version": REQUEST_SCHEMA_VERSION,
        "request_id": f"archify-e2e-{spec.case_id}",
        "operation": spec.operation,
        "diagram_type": spec.diagram_type,
        "source": {"format": "archify_typed_ir", "path": str(layout.source.resolve())},
        "output": {
            "artifact_path": str(layout.artifact.resolve()),
            "quality": quality,
            "visual_check": "skip" if spec.operation == "compare" else "required",
        },
        "backend_policy": {
            "mode": "archify_required",
            "legacy_fallback": "deny",
            "semantic_loss": "reject",
        },
    }
    if spec.operation == "compare":
        assert layout.baseline is not None
        request["baseline"] = {"format": "archify_typed_ir", "path": str(layout.baseline.resolve())}
    else:
        request["output"]["export"] = {
            "svg_path": str(layout.svg.resolve()),
            "png_path": str(layout.png.resolve()),
            "theme": "dark",
        }
    if spec.operation == "patch":
        assert layout.patch is not None and layout.patched_source is not None
        request["patch"] = {"format": PATCH_SCHEMA_VERSION, "path": str(layout.patch.resolve())}
        request["output"]["patched_source_path"] = str(layout.patched_source.resolve())
    return request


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


def _capture_git_state(seed: Path, temp_root: Path) -> tuple[dict[str, Any], bytes]:
    """Capture Archify repository identity without acquiring optional Git locks."""

    environment = dict(os.environ)
    environment.update(
        {
            "GIT_OPTIONAL_LOCKS": "0",
            "TEMP": str(temp_root),
            "TMP": str(temp_root),
            "TMPDIR": str(temp_root),
        }
    )
    records: list[dict[str, Any]] = []

    def run(arguments: Sequence[str]) -> bytes:
        argv = ["git", "-c", "core.fsmonitor=false", "-C", str(seed.resolve()), *arguments]
        try:
            completed = subprocess.run(
                argv,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
                check=False,
                shell=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RunnerError(f"could not capture read-only Archify Git state: {exc}") from exc
        records.append(
            {
                "argv": argv,
                "exit_code": completed.returncode,
                "stdout_bytes": len(completed.stdout),
                "stdout_sha256": _sha256_bytes(completed.stdout),
                "stderr_bytes": len(completed.stderr),
                "stderr_sha256": _sha256_bytes(completed.stderr),
            }
        )
        if completed.returncode != 0:
            stderr = completed.stderr.decode("utf-8", "replace").strip()
            raise RunnerError(f"read-only Archify Git command failed ({completed.returncode}): {stderr}")
        return completed.stdout

    root_bytes = run(("rev-parse", "--show-toplevel"))
    try:
        repository_root = Path(root_bytes.decode("utf-8").strip()).resolve()
    except (UnicodeError, ValueError) as exc:
        raise RunnerError(f"Archify Git root is not a valid path: {exc}") from exc
    if not repository_root.is_dir():
        raise RunnerError("Archify Git root is not a directory")
    seed = repository_root
    head_bytes = run(("rev-parse", "--verify", "HEAD"))
    head = head_bytes.decode("ascii", "strict").strip()
    if re.fullmatch(r"[0-9a-fA-F]{40,64}", head) is None:
        raise RunnerError("Archify Git HEAD is not a full object ID")
    porcelain = run(("status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"))
    return (
        {
            "repository_root": str(repository_root),
            "head": head.lower(),
            "porcelain": porcelain.decode("utf-8", "replace"),
            "porcelain_bytes": len(porcelain),
            "porcelain_sha256": _sha256_bytes(porcelain),
            "commands": records,
        },
        porcelain,
    )


def _expected_phase_argv(spec: CaseSpec, layout: CaseLayout, quality: str, phase: str) -> list[str]:
    source = layout.patched_source if spec.operation == "patch" and phase in {"validate", "deliver"} else layout.source
    assert source is not None
    if phase == "validate":
        return ["validate", spec.diagram_type, str(source.resolve()), "--quality", quality, "--json"]
    if phase == "deliver":
        return [
            "deliver",
            spec.diagram_type,
            str(source.resolve()),
            str(layout.artifact.resolve()),
            "--quality",
            quality,
            "--json",
        ]
    if phase == "compare":
        assert layout.baseline is not None
        return [
            "compare",
            "architecture",
            str(layout.baseline.resolve()),
            str(layout.source.resolve()),
            str(layout.artifact.resolve()),
            "--quality",
            quality,
            "--json",
        ]
    if phase == "visual-check":
        return ["visual-check", str(layout.artifact.resolve()), "--json"]
    if phase == "export":
        return [
            "export",
            str(layout.artifact.resolve()),
            "--svg",
            str(layout.svg.resolve()),
            "--png",
            str(layout.png.resolve()),
            "--theme",
            "dark",
            "--json",
        ]
    return []


def _verify_phases(
    spec: CaseSpec,
    layout: CaseLayout,
    quality: str,
    result: Mapping[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> dict[str, Mapping[str, Any]]:
    operational_names = {"patch", "validate", "deliver", "export", "compare", "visual-check"}
    phases_list = [
        phase
        for phase in _sequence(_mapping(result.get("engine_evidence")).get("phases"))
        if isinstance(phase, dict) and phase.get("phase") in operational_names
    ]
    names = [str(phase.get("phase")) for phase in phases_list]
    expected = list(spec.expected_phases)
    _check(checks, errors, "phase.order", names == expected, f"expected {expected}, got {names}")
    phases = {str(phase.get("phase")): phase for phase in phases_list}
    for name in expected:
        phase = phases.get(name, {})
        receipt = _mapping(phase.get("receipt"))
        stdout_sha256 = phase.get("stdout_sha256")
        receipt_schema: Any = PATCH_RESULT_SCHEMA_VERSION if name == "patch" else 1
        expected_termination = "not_applicable" if name == "patch" else "completed"
        common_ok = (
            phase.get("status") == "pass"
            and phase.get("returncode") == 0
            and phase.get("timed_out") is False
            and phase.get("stdout_truncated") is False
            and phase.get("stderr_truncated") is False
            and phase.get("termination_reason") == expected_termination
            and phase.get("launch_error") is None
            and isinstance(phase.get("stdout_bytes"), int)
            and phase.get("stdout_bytes") >= 0
            and isinstance(phase.get("stderr_bytes"), int)
            and phase.get("stderr_bytes") >= 0
            and isinstance(stdout_sha256, str)
            and SHA256_RE.fullmatch(stdout_sha256) is not None
            and receipt.get("parse_status") == "valid"
            and receipt.get("schema_version") == receipt_schema
            and receipt.get("ok") is True
            and receipt.get("command") == name
            and receipt.get("sha256") == stdout_sha256
            and isinstance(receipt.get("raw"), dict)
        )
        _check(checks, errors, f"phase.{name}.receipt", common_ok, f"{name} phase is not a passing bound receipt")
        argv = phase.get("argv")
        if name == "patch":
            argv_ok = argv == []
        else:
            expected_argv = _expected_phase_argv(spec, layout, quality, name)
            try:
                command_index = argv.index(name) if isinstance(argv, list) else -1
            except ValueError:
                command_index = -1
            argv_ok = command_index >= 0 and argv[command_index:] == expected_argv
        _check(checks, errors, f"phase.{name}.argv", argv_ok, f"{name} argv does not match the public CLI contract")
    return phases


def _verify_validate_receipt(
    spec: CaseSpec,
    source: Path,
    quality: str,
    phase: Mapping[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> None:
    raw = _mapping(_mapping(phase.get("receipt")).get("raw"))
    receipt_checks = _sequence(raw.get("checks"))
    named = {
        item.get("name")
        for item in receipt_checks
        if isinstance(item, dict) and item.get("ok") is True and isinstance(item.get("name"), str)
    }
    composition = _mapping(raw.get("composition"))
    summary = _mapping(composition.get("summary"))
    valid = (
        raw.get("schemaVersion") == 1
        and raw.get("ok") is True
        and raw.get("command") == "validate"
        and raw.get("type") == spec.diagram_type
        and Path(str(raw.get("input", ""))).resolve() == source.resolve()
        and REQUIRED_CHECKS <= named
        and composition.get("profile") == quality
        and composition.get("status") == "pass"
        and summary.get("errors") == 0
        and (quality != "showcase" or summary.get("warnings") == 0)
    )
    _check(checks, errors, "receipt.validate.contract", valid, "validate receipt contract is incomplete or mismatched")


def _verify_deliver_receipt(
    spec: CaseSpec,
    source: Path,
    layout: CaseLayout,
    quality: str,
    phase: Mapping[str, Any],
    primary: Mapping[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> None:
    raw = _mapping(_mapping(phase.get("receipt")).get("raw"))
    specification = _mapping(raw.get("specification"))
    artifact = _mapping(raw.get("artifact"))
    validation = _mapping(raw.get("validation"))
    source_identity = _file_identity(source)
    valid = (
        raw.get("schemaVersion") == 1
        and raw.get("ok") is True
        and raw.get("command") == "deliver"
        and raw.get("type") == spec.diagram_type
        and Path(str(raw.get("input", ""))).resolve() == source.resolve()
        and Path(str(raw.get("output", ""))).resolve() == layout.artifact.resolve()
        and specification.get("bytes") == source_identity["bytes"]
        and specification.get("sha256") == source_identity["sha256"]
        and artifact.get("bytes") == primary.get("bytes")
        and artifact.get("sha256") == primary.get("sha256")
        and isinstance(validation.get("checksPassed"), int)
        and validation.get("checksPassed") == validation.get("checkCount")
        and validation.get("checkCount", 0) >= len(REQUIRED_CHECKS)
        and validation.get("compositionProfile") == quality
        and validation.get("compositionStatus") == "pass"
        and validation.get("errors") == 0
        and (quality != "showcase" or validation.get("warnings") == 0)
    )
    _check(checks, errors, "receipt.deliver.contract", valid, "deliver receipt identity or validation contract mismatched")


def _compare_oracle(
    raw: Mapping[str, Any],
    layout: CaseLayout,
    primary: Mapping[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> None:
    assert layout.baseline is not None
    base_identity = _file_identity(layout.baseline)
    head_identity = _file_identity(layout.source)
    validation = _mapping(raw.get("validation"))
    base = _mapping(raw.get("base"))
    head = _mapping(raw.get("head"))
    artifact = _mapping(raw.get("artifact"))
    contract = (
        raw.get("schemaVersion") == 1
        and raw.get("ok") is True
        and raw.get("command") == "compare"
        and raw.get("type") == "architecture"
        and raw.get("completeness") == "complete"
        and raw.get("proofLevel") == "authored"
        and base.get("rawSha256") == base_identity["sha256"]
        and base.get("bytes") == base_identity["bytes"]
        and head.get("rawSha256") == head_identity["sha256"]
        and head.get("bytes") == head_identity["bytes"]
        and artifact.get("sha256") == primary.get("sha256")
        and artifact.get("bytes") == primary.get("bytes")
        and isinstance(validation.get("checkCount"), int)
        and validation.get("checkCount", 0) > 0
        and validation.get("checksPassed") == validation.get("checkCount")
        and validation.get("baseComposition") == "pass"
        and validation.get("headComposition") == "pass"
    )
    _check(checks, errors, "receipt.compare.contract", contract, "compare completeness, proof, identity, or validation mismatched")
    summary = _mapping(raw.get("summary"))
    components_summary = _mapping(summary.get("components"))
    connections_summary = _mapping(summary.get("connections"))
    summary_ok = (
        {key: components_summary.get(key) for key in ("added", "changed", "removed", "moved")}
        == {"added": 1, "changed": 1, "removed": 1, "moved": 1}
        and {key: connections_summary.get(key) for key in ("added", "changed", "removed", "rerouted")}
        == {"added": 1, "changed": 2, "removed": 1, "rerouted": 1}
    )
    _check(checks, errors, "receipt.compare.summary", summary_ok, "compare authored-change summary drifted")
    changes = _mapping(raw.get("changes"))
    component_status = {
        item.get("id"): item.get("status")
        for item in _sequence(changes.get("components"))
        if isinstance(item, dict)
    }
    connection_status = {
        item.get("id"): item.get("status")
        for item in _sequence(changes.get("connections"))
        if isinstance(item, dict)
    }
    expected_components = {"cache": "removed", "checkout": "changed", "fraud": "added", "queue": "moved"}
    expected_connections = {
        "authorize-payment": "changed",
        "fraud-check": "added",
        "persist-order": "changed",
        "publish-order": "rerouted",
        "session-read": "removed",
    }
    _check(
        checks,
        errors,
        "receipt.compare.changes",
        component_status == expected_components and connection_status == expected_connections,
        "compare stable-ID change inventory drifted",
    )


def _patch_oracle(
    layout: CaseLayout,
    patch_phase: Mapping[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> None:
    assert layout.patch is not None and layout.patched_source is not None
    original = _read_json(layout.source, "patch source")
    patched = _read_json(layout.patched_source, "patched Typed Source")
    expected = _strict_json_loads(json.dumps(original, allow_nan=False))
    components = expected.get("components") if isinstance(expected, dict) else None
    matches = [item for item in components or [] if isinstance(item, dict) and item.get("id") == "cache"]
    exact_target = len(matches) == 1
    if exact_target:
        matches[0]["pos"] = [640, 100]
    _check(
        checks,
        errors,
        "patch.exact_diff",
        exact_target and patched == expected,
        "patched source differs from the exact cache.pos stable-ID edit",
    )
    raw = _mapping(_mapping(patch_phase.get("receipt")).get("raw"))
    operations = _sequence(raw.get("operations"))
    operation = _mapping(operations[0]) if len(operations) == 1 else {}
    source_identity = _file_identity(layout.source)
    output_identity = _file_identity(layout.patched_source)
    receipt_ok = (
        raw.get("result_schema_version") == PATCH_RESULT_SCHEMA_VERSION
        and raw.get("patch_schema_version") == PATCH_SCHEMA_VERSION
        and _mapping(raw.get("source")).get("bytes") == source_identity["bytes"]
        and _mapping(raw.get("source")).get("sha256") == source_identity["sha256"]
        and Path(str(_mapping(raw.get("source")).get("path", ""))).resolve() == layout.source.resolve()
        and _mapping(raw.get("output")).get("bytes") == output_identity["bytes"]
        and _mapping(raw.get("output")).get("sha256") == output_identity["sha256"]
        and Path(str(_mapping(raw.get("output")).get("path", ""))).resolve() == layout.patched_source.resolve()
        and operation.get("target_kind") == "node"
        and operation.get("target_id") == "cache"
        and operation.get("collection") == "components"
        and operation.get("changed") is True
        and operation.get("fields") == ["pos"]
        and raw.get("validation") == "not_performed"
    )
    _check(checks, errors, "patch.receipt", receipt_ok, "synthetic patch receipt is incomplete or identity-unbound")


def _declared_path(value: Any, parent: Path) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = Path(value)
    return candidate.resolve() if candidate.is_absolute() else (parent / candidate).resolve()


def _verify_export_receipt(
    layout: CaseLayout,
    primary: Mapping[str, Any],
    roles: Mapping[str, Mapping[str, Any]],
    phase: Mapping[str, Any],
    artifact_payloads: Mapping[Path, bytes],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> None:
    raw = _mapping(_mapping(phase.get("receipt")).get("raw"))
    artifact = _mapping(raw.get("artifact"))
    outputs = _mapping(raw.get("outputs"))
    svg = _mapping(outputs.get("svg"))
    png = _mapping(outputs.get("png"))
    svg_artifact = roles.get("diagram_svg", {})
    png_artifact = roles.get("diagram_png", {})
    contract_ok = (
        raw.get("schemaVersion") == 1
        and raw.get("ok") is True
        and raw.get("command") == "export"
        and raw.get("status") == "pass"
        and raw.get("theme") == "dark"
        and raw.get("inputUnchanged") is True
        and Path(str(artifact.get("path", ""))).resolve() == layout.artifact.resolve()
        and artifact.get("bytes") == primary.get("bytes")
        and artifact.get("sha256") == primary.get("sha256")
        and Path(str(svg.get("path", ""))).resolve() == layout.svg.resolve()
        and svg.get("bytes") == svg_artifact.get("bytes")
        and svg.get("sha256") == svg_artifact.get("sha256")
        and Path(str(png.get("path", ""))).resolve() == layout.png.resolve()
        and png.get("bytes") == png_artifact.get("bytes")
        and png.get("sha256") == png_artifact.get("sha256")
    )
    _check(checks, errors, "export.contract", contract_ok, "export receipt does not bind HTML/SVG/PNG identities")
    try:
        svg_root = ET.fromstring(artifact_payloads[layout.svg.resolve()])
        svg_valid = svg_root.tag in {"svg", "{http://www.w3.org/2000/svg}svg"}
    except (KeyError, ET.ParseError):
        svg_valid = False
    try:
        png_valid = artifact_payloads[layout.png.resolve()].startswith(b"\x89PNG\r\n\x1a\n")
    except KeyError:
        png_valid = False
    _check(checks, errors, "export.svg_valid", svg_valid, "exported SVG is not well-formed SVG")
    _check(checks, errors, "export.png_valid", png_valid, "exported PNG has no valid PNG signature")


def _verify_final_artifact_snapshot(
    layout: CaseLayout,
    initial: Mapping[Path, tuple[dict[str, Any], tuple[int, int, int, int, int]]],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> None:
    final: dict[Path, tuple[dict[str, Any], tuple[int, int, int, int, int]]] = {}
    safe = True
    try:
        entries = list(layout.artifact_dir.iterdir())
    except OSError:
        entries = []
        safe = False
    for entry in entries:
        try:
            identity, _, stat_identity = _read_stable_regular_file(entry)
            final[Path(identity["path"])] = (identity, stat_identity)
        except (OSError, ValueError):
            safe = False
    expected = {
        path: snapshot
        for path, snapshot in initial.items()
        if path.parent == layout.artifact_dir.resolve()
    }
    _check(
        checks,
        errors,
        "artifact.final_snapshot_regular",
        safe,
        "final artifact directory contains an unsafe or unstable entry",
    )
    _check(
        checks,
        errors,
        "artifact.final_snapshot_identity",
        final == expected,
        "artifact directory identity changed after an oracle consumed its initial stable payload",
    )


def _verify_artifacts(
    spec: CaseSpec,
    layout: CaseLayout,
    result: Mapping[str, Any],
    phases: Mapping[str, Mapping[str, Any]],
    quality: str,
    checks: list[dict[str, Any]],
    errors: list[str],
) -> tuple[
    list[dict[str, Any]],
    dict[str, Mapping[str, Any]],
    dict[Path, bytes],
    dict[Path, tuple[dict[str, Any], tuple[int, int, int, int, int]]],
]:
    values = [item for item in _sequence(_mapping(result.get("engine_evidence")).get("artifacts")) if isinstance(item, dict)]
    expected_roles = {spec.primary_role}
    if spec.operation != "compare":
        expected_roles.update({"delivery_receipt", "diagram_svg", "diagram_png"})
    if spec.operation != "compare":
        expected_roles.update({"visual_receipt", "visual_contactSheet"})
        expected_roles.update(f"visual_screenshot_{index}" for index in range(4))
    if spec.operation == "compare":
        expected_roles.add("architecture_delta_receipt")
    if spec.operation == "patch":
        expected_roles.add("patched_source")
    roles = {str(item.get("role")): item for item in values}
    _check(
        checks,
        errors,
        "artifact.roles",
        len(values) == len(expected_roles) and set(roles) == expected_roles,
        f"expected exact artifact roles {sorted(expected_roles)}, got {sorted(roles)}",
    )
    recomputed: list[dict[str, Any]] = []
    artifact_snapshots: dict[Path, tuple[dict[str, Any], tuple[int, int, int, int, int]]] = {}
    artifact_payloads: dict[Path, bytes] = {}
    seen: set[Path] = set()
    for index, item in enumerate(values):
        path_value = item.get("path")
        raw_path = Path(path_value) if isinstance(path_value, str) and path_value else None
        path: Path | None = None
        role = str(item.get("role") or "")
        exists = False
        identity: dict[str, Any] | None = None
        stat_identity: tuple[int, int, int, int, int] | None = None
        if raw_path is not None and raw_path.is_absolute():
            try:
                identity, payload, stat_identity = _read_stable_regular_file(raw_path)
                path = Path(identity["path"])
                exists = True
            except (OSError, ValueError):
                exists = False
        _check(checks, errors, f"artifact.{index}.exists", exists, f"artifact is missing or unsafe: {path_value}")
        if path is None or not exists:
            continue
        expected_parent = layout.patched_dir if role == "patched_source" else layout.artifact_dir
        _check(
            checks,
            errors,
            f"artifact.{index}.directory",
            path.parent == expected_parent.resolve(),
            f"artifact is outside its exact isolated directory: {path}",
        )
        _check(checks, errors, f"artifact.{index}.unique", path not in seen, f"duplicate artifact path: {path}")
        seen.add(path)
        if not exists:
            continue
        assert identity is not None and stat_identity is not None
        artifact_snapshots[path] = (identity, stat_identity)
        artifact_payloads[path] = payload
        normalized_identity = {**identity, "role": role, "source_phase": item.get("source_phase")}
        recomputed.append(normalized_identity)
        _check(
            checks,
            errors,
            f"artifact.{index}.identity",
            identity["bytes"] == item.get("bytes") and identity["sha256"] == item.get("sha256"),
            f"normalized identity differs from bytes on disk: {path}",
        )
    directory_entries = list(layout.artifact_dir.iterdir())
    directory_snapshots: dict[Path, tuple[dict[str, Any], tuple[int, int, int, int, int]]] = {}
    directory_entries_safe = True
    for entry in directory_entries:
        try:
            identity, _, stat_identity = _read_stable_regular_file(entry)
            directory_snapshots[Path(identity["path"])] = (identity, stat_identity)
        except (OSError, ValueError):
            directory_entries_safe = False
    _check(
        checks,
        errors,
        "artifact.directory_entries_regular",
        directory_entries_safe,
        "artifact directory contains a symlink, directory, or non-regular entry",
    )
    on_disk = set(directory_snapshots)
    normalized_engine = {
        Path(str(item.get("path"))).resolve()
        for item in values
        if item.get("role") != "patched_source" and isinstance(item.get("path"), str)
    }
    _check(
        checks,
        errors,
        "artifact.directory_inventory",
        on_disk == normalized_engine,
        "artifact directory contains missing or unnormalized files",
    )
    artifact_directory_snapshots = {
        path: snapshot
        for path, snapshot in artifact_snapshots.items()
        if path.parent == layout.artifact_dir.resolve()
    }
    _check(
        checks,
        errors,
        "artifact.directory_inventory_identity",
        directory_snapshots == artifact_directory_snapshots,
        "artifact directory entries changed between normalized identity and exact inventory reads",
    )
    primary = roles.get(spec.primary_role, {})
    primary_ok = (
        Path(str(primary.get("path", ""))).resolve() == layout.artifact.resolve()
        and primary.get("source_phase") == ("compare" if spec.operation == "compare" else "deliver")
        and primary.get("receipt_digest_match") is True
    )
    _check(checks, errors, "artifact.primary", primary_ok, "primary HTML is not receipt-bound to the requested path")
    if spec.operation != "compare":
        exported_ok = (
            Path(str(roles.get("diagram_svg", {}).get("path", ""))).resolve() == layout.svg.resolve()
            and roles.get("diagram_svg", {}).get("source_phase") == "export"
            and roles.get("diagram_svg", {}).get("receipt_digest_match") is True
            and Path(str(roles.get("diagram_png", {}).get("path", ""))).resolve() == layout.png.resolve()
            and roles.get("diagram_png", {}).get("source_phase") == "export"
            and roles.get("diagram_png", {}).get("receipt_digest_match") is True
        )
        _check(
            checks,
            errors,
            "artifact.exports",
            exported_ok,
            "SVG/PNG exports are not receipt-bound to requested paths",
        )
        _verify_export_receipt(
            layout,
            primary,
            roles,
            phases.get("export", {}),
            artifact_payloads,
            checks,
            errors,
        )
    if spec.operation in {"deliver", "patch"}:
        source = layout.patched_source if spec.operation == "patch" else layout.source
        assert source is not None
        _verify_validate_receipt(spec, source, quality, phases.get("validate", {}), checks, errors)
        _verify_deliver_receipt(spec, source, layout, quality, phases.get("deliver", {}), primary, checks, errors)
        deliver_raw = _mapping(_mapping(phases.get("deliver", {}).get("receipt")).get("raw"))
        delivery_sidecar = roles.get("delivery_receipt", {})
        delivery_sidecar_raw_path = Path(str(delivery_sidecar.get("path", "")))
        delivery_sidecar_path = delivery_sidecar_raw_path.resolve()
        try:
            delivery_sidecar_value = _strict_json_loads(
                artifact_payloads[delivery_sidecar_path].decode("utf-8")
            )
        except (KeyError, UnicodeError, ValueError):
            delivery_sidecar_value = None
        delivery_sidecar_ok = (
            delivery_sidecar_path in artifact_payloads
            and delivery_sidecar_path == layout.artifact.with_suffix(".receipt.json").resolve()
            and delivery_sidecar.get("source_phase") == "deliver"
            and delivery_sidecar.get("receipt_digest_match") is True
            and delivery_sidecar_value == deliver_raw
            and delivery_sidecar.get("sha256") == phases.get("deliver", {}).get("stdout_sha256")
        )
        _check(
            checks,
            errors,
            "artifact.delivery_sidecar",
            delivery_sidecar_ok,
            "delivery receipt is not adjacent, regular, and stdout-bound",
        )
    else:
        compare_raw = _mapping(_mapping(phases.get("compare", {}).get("receipt")).get("raw"))
        _compare_oracle(compare_raw, layout, primary, checks, errors)
        sidecar = roles.get("architecture_delta_receipt", {})
        sidecar_raw_path = Path(str(sidecar.get("path", "")))
        sidecar_path = sidecar_raw_path.resolve()
        try:
            sidecar_value = _strict_json_loads(artifact_payloads[sidecar_path].decode("utf-8"))
        except (KeyError, UnicodeError, ValueError):
            sidecar_value = None
        sidecar_ok = (
            sidecar_path in artifact_payloads
            and sidecar_path == layout.artifact.with_suffix(".receipt.json").resolve()
            and sidecar.get("source_phase") == "compare"
            and sidecar.get("receipt_digest_match") is True
            and sidecar_value == compare_raw
            and sidecar.get("sha256") == phases.get("compare", {}).get("stdout_sha256")
        )
        _check(checks, errors, "artifact.compare_sidecar", sidecar_ok, "compare sidecar is not adjacent and stdout-bound")
    if spec.operation == "patch":
        patched_artifact = roles.get("patched_source", {})
        patched_ok = (
            Path(str(patched_artifact.get("path", ""))).resolve() == layout.patched_source.resolve()
            and patched_artifact.get("source_phase") == "patch"
            and patched_artifact.get("receipt_digest_match") is True
        )
        _check(checks, errors, "artifact.patched_source", patched_ok, "patched source artifact is not patch-receipt-bound")
        _patch_oracle(layout, phases.get("patch", {}), checks, errors)
    _verify_final_artifact_snapshot(layout, artifact_snapshots, checks, errors)
    return recomputed, roles, artifact_payloads, artifact_snapshots


def _verify_visual(
    layout: CaseLayout,
    primary: Mapping[str, Any],
    roles: Mapping[str, Mapping[str, Any]],
    visual_phase: Mapping[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
    artifact_payloads: Mapping[Path, bytes],
    artifact_snapshots: Mapping[Path, tuple[dict[str, Any], tuple[int, int, int, int, int]]],
) -> dict[str, Any]:
    raw = _mapping(_mapping(visual_phase.get("receipt")).get("raw"))
    artifact = _mapping(raw.get("artifact"))
    containment = _mapping(raw.get("containment"))
    captures = _mapping(raw.get("captures"))
    sidecars = _mapping(raw.get("sidecars"))
    objective = _mapping(raw.get("objectiveChecks"))
    objective_rows = _sequence(objective.get("checks"))
    objective_ids = {
        str(item.get("id"))
        for item in objective_rows
        if isinstance(item, dict) and item.get("status") == "pass"
    }
    required_objective_ids = REQUIRED_OBJECTIVE_CHECKS
    delivery_sidecar = roles.get("delivery_receipt", {})
    delivery_raw: Mapping[str, Any] = {}
    source: Mapping[str, Any] = {}
    source_identity: dict[str, Any] = {}
    source_stat: tuple[int, int, int, int, int] | None = None
    try:
        delivery_path = Path(str(delivery_sidecar.get("path", "")))
        delivery_raw = _mapping(
            _strict_json_loads(artifact_payloads[delivery_path.resolve()].decode("utf-8"))
        )
        source_path = Path(str(delivery_raw.get("input", "")))
        source_identity, source_payload, source_stat = _read_stable_regular_file(
            source_path,
            maximum_bytes=MAX_JSON_BYTES,
        )
        source = _mapping(_strict_json_loads(source_payload.decode("utf-8")))
    except (KeyError, OSError, UnicodeError, ValueError):
        delivery_path = Path("")
        source_path = Path("")
    diagram_type = delivery_raw.get("type")
    nodes = source.get(SEMANTIC_COLLECTIONS.get(str(diagram_type), ""))
    edges = source.get(RELATIONSHIP_COLLECTIONS.get(str(diagram_type), ""))
    expected_inventory = {
        "diagramType": diagram_type,
        "nodeCount": len(nodes) if isinstance(nodes, list) else None,
        "edgeCount": len(edges) if isinstance(edges, list) else None,
        "criticalLabelCount": (
            len(nodes)
            + sum(bool(_semantic_text(item.get("label"))) for item in edges if isinstance(item, dict))
            if isinstance(nodes, list) and isinstance(edges, list)
            else None
        ),
        "nodeFingerprint": (
            _semantic_fingerprint(
                [
                    [_semantic_text(item.get("id"), 120), _semantic_text(item.get("label"))]
                    for item in nodes
                    if isinstance(item, dict)
                ]
            )
            if isinstance(nodes, list)
            else None
        ),
        "edgeFingerprint": (
            _semantic_fingerprint(
                [
                    [
                        str(index),
                        _semantic_text(item.get("id"), 120) if item.get("id") is not None else "",
                        _semantic_text(item.get("from"), 120),
                        _semantic_text(item.get("to"), 120),
                        _semantic_text(item.get("label")) if item.get("label") is not None else "",
                    ]
                    for index, item in enumerate(edges)
                    if isinstance(item, dict)
                ]
            )
            if isinstance(edges, list)
            else None
        ),
        "specification": {
            "file": source_path.name,
            "bytes": source_identity.get("bytes"),
            "sha256": source_identity.get("sha256"),
        },
    }
    delivery_validation = _mapping(delivery_raw.get("validation"))
    expected_validation = {
        "checksPassed": delivery_validation.get("checksPassed"),
        "checkCount": delivery_validation.get("checkCount"),
        "compositionStatus": delivery_validation.get("compositionStatus"),
    }
    artifact_checks = _mapping(raw.get("artifactChecks"))
    inventory = _mapping(artifact_checks.get("inventory"))
    inventory_specification = _mapping(inventory.get("specification"))
    semantic_rows = [
        item
        for item in objective_rows
        if isinstance(item, dict) and item.get("id") == "semantic-inventory"
    ]
    semantic_observed = _mapping(semantic_rows[0].get("observed")) if len(semantic_rows) == 1 else {}
    artifact_binding_ok = (
        set(artifact_checks) == {"status", "source", "validation", "inventory"}
        and artifact_checks.get("status") == "bound-pass"
        and artifact_checks.get("source") == delivery_path.name
        and artifact_checks.get("validation") == expected_validation
        and set(inventory)
        == {
            "diagramType",
            "nodeCount",
            "edgeCount",
            "criticalLabelCount",
            "nodeFingerprint",
            "edgeFingerprint",
            "specification",
        }
        and inventory == expected_inventory
        and inventory_specification
        == {
            "file": source_path.name,
            "bytes": source_identity.get("bytes"),
            "sha256": source_identity.get("sha256"),
        }
        and len(semantic_rows) == 1
        and semantic_rows[0].get("status") == "pass"
        and semantic_observed
        == {
            "mismatchedViewports": 0,
            "expectedNodes": expected_inventory["nodeCount"],
            "expectedEdges": expected_inventory["edgeCount"],
            "expectedCriticalLabels": expected_inventory["criticalLabelCount"],
        }
    )
    viewports = _sequence(containment.get("viewports"))
    viewport_matrix = {
        (item.get("width"), item.get("height"))
        for item in viewports
        if isinstance(item, dict)
        and item.get("ok") is True
        and item.get("overflowX") is False
        and item.get("overflowY") is False
    }
    screenshots = _sequence(captures.get("screenshots"))
    capture_matrix = {
        (item.get("width"), item.get("height"), item.get("theme"))
        for item in screenshots
        if isinstance(item, dict)
        and item.get("ok") is True
        and item.get("overflowX") is False
        and item.get("overflowY") is False
        and isinstance(item.get("file"), str)
        and bool(item.get("file"))
        and isinstance(item.get("bytes"), int)
        and item.get("bytes") > 0
        and isinstance(item.get("sha256"), str)
        and SHA256_RE.fullmatch(item["sha256"]) is not None
    }
    shape = (
        raw.get("schemaVersion") == 1
        and raw.get("ok") is True
        and raw.get("command") == "visual-check"
        and raw.get("status") == "pass"
        and raw.get("visualReview") == "pending"
        and Path(str(artifact.get("path", ""))).resolve() == layout.artifact.resolve()
        and artifact.get("bytes") == primary.get("bytes")
        and artifact.get("sha256") == primary.get("sha256")
        and containment.get("status") == "pass"
        and viewport_matrix == VISUAL_VIEWPORTS
        and captures.get("status") == "pass"
        and len(screenshots) == 4
        and capture_matrix == CAPTURE_MATRIX
        and objective.get("status") == "pass"
        and len(objective_rows) == len(required_objective_ids)
        and objective_ids == required_objective_ids
        and raw.get("diagnostics") == []
        and raw.get("diagnosticCount") == 0
        and raw.get("diagnosticsTruncated") is False
        and artifact_binding_ok
    )
    _check(checks, errors, "visual.contract", shape, "visual-check receipt, containment, or capture matrix mismatched")
    receipt_path = _declared_path(sidecars.get("receipt"), layout.artifact_dir)
    contact_path = _declared_path(sidecars.get("contactSheet"), layout.artifact_dir)
    contact_evidence = _mapping(captures.get("contactSheetEvidence"))
    declared_screenshots = {
        _declared_path(item.get("file"), layout.artifact_dir)
        for item in screenshots
        if isinstance(item, dict)
    }
    normalized_screenshots = {
        Path(str(item.get("path"))).resolve()
        for role, item in roles.items()
        if role.startswith("visual_screenshot_")
    }
    try:
        visual_sidecar_value = (
            _strict_json_loads(artifact_payloads[receipt_path].decode("utf-8"))
            if receipt_path is not None
            else None
        )
    except (KeyError, UnicodeError, ValueError):
        visual_sidecar_value = None
    sidecar_ok = (
        receipt_path == Path(str(roles.get("visual_receipt", {}).get("path", ""))).resolve()
        and contact_path == Path(str(roles.get("visual_contactSheet", {}).get("path", ""))).resolve()
        and declared_screenshots == normalized_screenshots
        and receipt_path is not None
        and receipt_path in artifact_payloads
        and visual_sidecar_value == raw
        and roles.get("visual_receipt", {}).get("sha256") == visual_phase.get("stdout_sha256")
        and all(path is not None and path.parent == layout.artifact_dir.resolve() for path in declared_screenshots)
        and contact_evidence.get("file") == sidecars.get("contactSheet")
        and contact_evidence.get("bytes") == roles.get("visual_contactSheet", {}).get("bytes")
        and contact_evidence.get("sha256") == roles.get("visual_contactSheet", {}).get("sha256")
        and all(
            roles.get(f"visual_screenshot_{index}", {}).get("bytes") == item.get("bytes")
            and roles.get(f"visual_screenshot_{index}", {}).get("sha256") == item.get("sha256")
            for index, item in enumerate(screenshots)
            if isinstance(item, dict)
        )
    )
    _check(checks, errors, "visual.sidecars", sidecar_ok, "visual sidecars/screenshots are missing, escaping, or stdout-unbound")
    source_unchanged = False
    if source_stat is not None:
        try:
            final_source_identity, _, final_source_stat = _read_stable_regular_file(
                source_path,
                maximum_bytes=MAX_JSON_BYTES,
            )
            source_unchanged = (
                final_source_identity == source_identity
                and final_source_stat == source_stat
            )
        except (OSError, ValueError):
            source_unchanged = False
    _check(
        checks,
        errors,
        "visual.source_snapshot_identity",
        source_unchanged,
        "delivery Typed Source identity changed after its stable payload was consumed",
    )
    _verify_final_artifact_snapshot(layout, artifact_snapshots, checks, errors)
    primary_snapshot = artifact_snapshots.get(layout.artifact.resolve())
    receipt_snapshot = artifact_snapshots.get(receipt_path) if receipt_path is not None else None
    contact_snapshot = artifact_snapshots.get(contact_path) if contact_path is not None else None
    return {
        "visual_review_status": "pending",
        "human_review_status": "not_performed",
        "primary": dict(primary_snapshot[0]) if primary_snapshot is not None else None,
        "receipt": dict(receipt_snapshot[0]) if receipt_snapshot is not None else None,
        "contact_sheet": dict(contact_snapshot[0]) if contact_snapshot is not None else None,
        "screenshots": [
            {
                **(
                    dict(artifact_snapshots[path][0])
                    if path is not None and path in artifact_snapshots
                    else {"path": str(path), "bytes": None, "sha256": None}
                ),
                "width": item.get("width"),
                "height": item.get("height"),
                "theme": item.get("theme"),
            }
            for item in screenshots
            if isinstance(item, dict)
            for path in [_declared_path(item.get("file"), layout.artifact_dir)]
        ],
        "containment_viewports": sorted([list(item) for item in viewport_matrix]),
        "objective_checks": {
            "status": objective.get("status"),
            "checks": objective_rows,
            "diagnostic_count": raw.get("diagnosticCount"),
            "diagnostics_truncated": raw.get("diagnosticsTruncated"),
        },
    }


def _common_result_checks(
    spec: CaseSpec,
    result: Mapping[str, Any],
    checks: list[dict[str, Any]],
    errors: list[str],
) -> None:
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
        routing.get("requested_type") == spec.diagram_type
        and routing.get("engine_type") == spec.diagram_type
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
    expected_visual_review = "not_requested" if spec.operation == "compare" else "pending"
    _check(
        checks,
        errors,
        "result.visual_review",
        engine.get("visual_review_status") == expected_visual_review,
        "visual review status does not match the requested operation",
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


def _run_case(
    spec: CaseSpec,
    args: argparse.Namespace,
    run_dir: Path,
    run_temp: Path,
    fixtures_root: Path,
    validators: Mapping[str, Any],
) -> dict[str, Any]:
    layout = _create_layout(spec, run_dir, run_temp)
    fixture_evidence: list[dict[str, Any]] = []
    origin, source_before, materialized_source = _materialize_fixture(
        fixtures_root,
        spec.source_fixture,
        layout.source,
        spec.diagram_type,
        args.quality,
        spec.origin_sha256,
        spec.array_additions,
    )
    production_complexity = (
        _enforce_production_complexity(spec.diagram_type, materialized_source)
        if spec.operation == "deliver"
        else None
    )
    source_fixture_evidence: dict[str, Any] = {
        "role": "source",
        "fixture": spec.source_fixture,
        "origin": origin,
        "candidate": source_before,
        "materialization": (
            "public_fixture_plus_test_only_array_additions"
            if spec.array_additions
            else "public_fixture_copy"
        ),
    }
    if spec.origin_sha256 is not None:
        source_fixture_evidence["expected_origin_sha256"] = spec.origin_sha256
    if spec.array_additions is not None:
        encoded_additions = _stable_json(spec.array_additions).encode("utf-8")
        source_fixture_evidence["matrix_array_additions"] = {
            "bytes": len(encoded_additions),
            "sha256": _sha256_bytes(encoded_additions),
            "runtime_conversion": False,
        }
    if production_complexity is not None:
        source_fixture_evidence["production_complexity"] = production_complexity
    fixture_evidence.append(source_fixture_evidence)
    if spec.operation == "compare":
        assert spec.baseline_fixture is not None and layout.baseline is not None
        base_origin, base_before, _ = _materialize_fixture(
            fixtures_root, spec.baseline_fixture, layout.baseline, spec.diagram_type, args.quality
        )
        fixture_evidence.append(
            {"role": "baseline", "fixture": spec.baseline_fixture, "origin": base_origin, "candidate": base_before}
        )
    if spec.operation == "patch":
        assert spec.patch is not None and layout.patch is not None
        patch_errors = _schema_errors(validators["patch"], spec.patch)
        if patch_errors:
            raise RunnerError(f"matrix stable-ID patch is schema-invalid: {'; '.join(patch_errors)}")
        _write_json(layout.patch, spec.patch)
    request = _build_request(spec, layout, args.quality)
    request_errors = _schema_errors(validators["request"], request)
    if request_errors:
        raise RunnerError(f"generated DiagramRequest is schema-invalid: {'; '.join(request_errors)}")
    _write_json(layout.request, request)
    protected = {
        "source": _file_identity(layout.source),
        "request": _file_identity(layout.request),
    }
    if layout.baseline:
        protected["baseline"] = _file_identity(layout.baseline)
    if layout.patch:
        protected["patch"] = _file_identity(layout.patch)
    origin_protected = {item["fixture"]: item["origin"] for item in fixture_evidence}
    command = _facade_argv(args, layout.request, layout.result, layout.temp_dir, layout.case_dir)
    started = datetime.now(timezone.utc).isoformat()
    outer_timeout = args.timeout_seconds * (len(spec.expected_phases) + 2) + 30
    try:
        completed = subprocess.run(
            command,
            cwd=str(layout.case_dir),
            env=_child_environment(layout.temp_dir, args.chrome),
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
    for label, before in protected.items():
        path = getattr(layout, label)
        after = _file_identity(path) if path and path.is_file() else None
        _check(checks, errors, f"input.{label}.immutable", after == before, f"{label} input was mutated")
    for fixture_name, before in origin_protected.items():
        origin_path = fixtures_root / fixture_name
        after = _file_identity(origin_path) if origin_path.is_file() else None
        _check(checks, errors, f"fixture.{fixture_name}.immutable", after == before, "public Archify fixture was mutated")

    try:
        stdout_result: Any = _strict_json_loads(stdout)
    except (TypeError, ValueError) as exc:
        stdout_result = None
        _check(checks, errors, "process.stdout_json", False, str(exc))
    else:
        _check(checks, errors, "process.stdout_json", isinstance(stdout_result, dict), "facade stdout is not a JSON object")
    result_value: Any = None
    if layout.result.is_file():
        try:
            result_value = _read_json(layout.result, "DiagramResult")
        except RunnerError as exc:
            _check(checks, errors, "result.read", False, str(exc))
    else:
        _check(checks, errors, "result.read", False, "DiagramResult is missing")
    if result_value is not None:
        _check(checks, errors, "result.stdout_match", result_value == stdout_result, "stdout and --result JSON differ")
        schema_errors = _schema_errors(validators["result"], result_value)
        _check(checks, errors, "result.schema", not schema_errors, "; ".join(schema_errors))
    result = _mapping(result_value)
    _check(
        checks,
        errors,
        "result.request_id",
        result.get("request_id") == request.get("request_id"),
        "DiagramResult request_id does not bind the submitted request",
    )
    _common_result_checks(spec, result, checks, errors)
    phases = _verify_phases(spec, layout, args.quality, result, checks, errors)
    artifacts, roles, artifact_payloads, artifact_snapshots = _verify_artifacts(
        spec,
        layout,
        result,
        phases,
        args.quality,
        checks,
        errors,
    )
    if spec.operation == "compare":
        visual = {
            "status": "not_requested",
            "visual_review_status": "not_requested",
            "human_review_status": "not_performed",
            "primary": _file_identity(layout.artifact) if layout.artifact.is_file() else None,
            "receipt": None,
            "contact_sheet": None,
            "screenshots": [],
            "containment_viewports": [],
        }
    else:
        visual = _verify_visual(
            layout,
            roles.get(spec.primary_role, {}),
            roles,
            phases.get("visual-check", {}),
            checks,
            errors,
            artifact_payloads,
            artifact_snapshots,
        )
    _check(
        checks,
        errors,
        "output.html",
        layout.artifact.is_file() and layout.artifact.stat().st_size > 0,
        "requested HTML artifact is missing or empty",
    )
    return {
        "case_id": spec.case_id,
        "operation": spec.operation,
        "diagram_type": spec.diagram_type,
        "status": "pass" if not errors else "fail",
        "started_at_utc": started,
        "ended_at_utc": datetime.now(timezone.utc).isoformat(),
        "command": command,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "stdout_sha256": _sha256_bytes(stdout.encode("utf-8")),
        "stderr_sha256": _sha256_bytes(stderr.encode("utf-8")),
        "stderr_summary": stderr[-4096:],
        "fixtures": fixture_evidence,
        "protected_inputs": protected,
        "request": request,
        "request_identity": _file_identity(layout.request),
        "result": result_value,
        "result_identity": _file_identity(layout.result) if layout.result.is_file() else None,
        "artifact_path": str(layout.artifact.resolve()),
        "normalized_artifacts": artifacts,
        "visual_inventory": visual,
        "checks": checks,
        "errors": errors,
    }


def _build_visual_manifest(cases: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    errors: list[str] = []
    counts = {
        "visual_primary_html": 0,
        "visual_receipt": 0,
        "delivery_receipt": 0,
        "contact_sheet": 0,
        "screenshots": 0,
        "compare_html": 0,
        "compare_receipt": 0,
        "patched_source": 0,
        "svg_exports": 0,
        "png_exports": 0,
    }
    viewport_theme_counts = {f"{width}x{height}.{theme}": 0 for width, height, theme in sorted(CAPTURE_MATRIX)}
    case_rows: list[dict[str, Any]] = []
    for case in cases:
        artifacts = [item for item in _sequence(case.get("normalized_artifacts")) if isinstance(item, dict)]
        roles = {str(item.get("role")): item for item in artifacts}
        compare_case = case.get("operation") == "compare"
        primary_role = "architecture_delta_html" if compare_case else "diagram_html"
        if primary_role in roles and compare_case:
            counts["compare_html"] += 1
        elif primary_role in roles:
            counts["visual_primary_html"] += 1
        if "visual_receipt" in roles:
            counts["visual_receipt"] += 1
        if "delivery_receipt" in roles:
            counts["delivery_receipt"] += 1
        if "visual_contactSheet" in roles:
            counts["contact_sheet"] += 1
        screenshot_roles = sorted(role for role in roles if role.startswith("visual_screenshot_"))
        counts["screenshots"] += len(screenshot_roles)
        if "architecture_delta_receipt" in roles:
            counts["compare_receipt"] += 1
        if "patched_source" in roles:
            counts["patched_source"] += 1
        if "diagram_svg" in roles:
            counts["svg_exports"] += 1
        if "diagram_png" in roles:
            counts["png_exports"] += 1
        visual = _mapping(case.get("visual_inventory"))
        for screenshot in _sequence(visual.get("screenshots")):
            if not isinstance(screenshot, dict):
                continue
            key = f"{screenshot.get('width')}x{screenshot.get('height')}.{screenshot.get('theme')}"
            if key in viewport_theme_counts:
                viewport_theme_counts[key] += 1
        if compare_case:
            visual_assets = [
                roles[role]
                for role in (primary_role, "architecture_delta_receipt")
                if role in roles
            ]
        else:
            visual_assets = [
                roles[role]
                for role in (
                    primary_role,
                    "delivery_receipt",
                    "visual_receipt",
                    "visual_contactSheet",
                    *screenshot_roles,
                    "diagram_svg",
                    "diagram_png",
                    "patched_source",
                )
                if role in roles
            ]
        case_rows.append(
            {
                "case_id": case.get("case_id"),
                "operation": case.get("operation"),
                "diagram_type": case.get("diagram_type"),
                "status": case.get("status"),
                "visual_review_status": "not_requested" if compare_case else "pending",
                "human_review_status": "not_performed",
                "assets": visual_assets,
            }
        )
    expected_counts = {
        "visual_primary_html": 6,
        "visual_receipt": 6,
        "delivery_receipt": 6,
        "contact_sheet": 6,
        "screenshots": 24,
        "compare_html": 1,
        "compare_receipt": 1,
        "patched_source": 1,
        "svg_exports": 6,
        "png_exports": 6,
    }
    if counts != expected_counts:
        errors.append(f"normalized artifact counts differ: expected {expected_counts}, got {counts}")
    if any(value != 6 for value in viewport_theme_counts.values()):
        errors.append(f"capture matrix counts differ: {viewport_theme_counts}")
    visual_asset_count = (
        counts["visual_primary_html"]
        + counts["delivery_receipt"]
        + counts["visual_receipt"]
        + counts["contact_sheet"]
        + counts["screenshots"]
        + counts["svg_exports"]
        + counts["png_exports"]
    )
    auxiliary_count = counts["compare_html"] + counts["compare_receipt"] + counts["patched_source"]
    if visual_asset_count != 60 or auxiliary_count != 3 or visual_asset_count + auxiliary_count != 63:
        errors.append("normalized bundle must contain 60 visual assets plus 3 auxiliary artifacts")
    enumerated_count = sum(len(_sequence(row.get("assets"))) for row in case_rows)
    if enumerated_count != visual_asset_count + auxiliary_count:
        errors.append(
            "case asset inventory does not enumerate every normalized visual/auxiliary artifact: "
            f"expected {visual_asset_count + auxiliary_count}, got {enumerated_count}"
        )
    return {
        "schema_version": VISUAL_MANIFEST_SCHEMA_VERSION,
        "status": "pass" if not errors else "fail",
        "visual_review_status": "pending",
        "human_review_status": "not_performed",
        "case_count": len(cases),
        "visual_case_count": 6,
        "visual_asset_count": visual_asset_count,
        "auxiliary_artifact_count": auxiliary_count,
        "normalized_artifact_count": visual_asset_count + auxiliary_count,
        "counts": counts,
        "viewport_theme_counts": viewport_theme_counts,
        "cases": case_rows,
        "errors": errors,
    }


def _write_review_bundle(run_dir: Path, visual_manifest: Mapping[str, Any]) -> dict[str, Any]:
    review_dir = run_dir / "visual-review"
    review_dir.mkdir(exist_ok=False)
    manifest_path = review_dir / "manifest.json"
    index_path = review_dir / "index.html"
    review_cases: list[dict[str, Any]] = []
    sections: list[str] = []
    for case in _sequence(visual_manifest.get("cases")):
        if not isinstance(case, dict):
            continue
        assets = [item for item in _sequence(case.get("assets")) if isinstance(item, dict)]
        review_assets: list[dict[str, Any]] = []
        links: list[str] = []
        for item in assets:
            path_value = item.get("path")
            if not isinstance(path_value, str):
                continue
            path = Path(path_value).resolve()
            relative = Path(os.path.relpath(path, review_dir)).as_posix()
            review_assets.append(
                {
                    "role": item.get("role"),
                    "relative_path": relative,
                    "bytes": item.get("bytes"),
                    "sha256": item.get("sha256"),
                }
            )
            role = str(item.get("role"))
            thumbnail = (
                f'<br><a href="{escape(relative, quote=True)}">'
                f'<img loading="lazy" src="{escape(relative, quote=True)}" '
                f'alt="{escape(role, quote=True)}" style="max-width:36rem;max-height:24rem"></a>'
                if role.startswith("visual_screenshot_")
                else ""
            )
            links.append(
                f'<li><a href="{escape(relative, quote=True)}">{escape(role)}</a>{thumbnail}</li>'
            )
        review_cases.append(
            {
                "case_id": case.get("case_id"),
                "operation": case.get("operation"),
                "diagram_type": case.get("diagram_type"),
                "visual_review_status": case.get("visual_review_status"),
                "human_review_status": "not_performed",
                "assets": review_assets,
            }
        )
        sections.append(
            f"<section><h2>{escape(str(case.get('case_id')))}</h2>"
            f"<p>{escape(str(case.get('operation')))} · {escape(str(case.get('diagram_type')))}</p>"
            f"<ul>{''.join(links)}</ul></section>"
        )
    manifest = {
        "schema_version": REVIEW_MANIFEST_SCHEMA_VERSION,
        "status": "pending",
        "visual_review_status": "pending",
        "human_review": {
            "status": "not_performed",
            "claim": False,
            "message": "Automated visual evidence only; no human visual-review PASS is claimed.",
        },
        "source_visual_manifest": {
            "schema_version": visual_manifest.get("schema_version"),
            "status": visual_manifest.get("status"),
            "normalized_artifact_count": visual_manifest.get("normalized_artifact_count"),
        },
        "cases": review_cases,
    }
    _write_json(manifest_path, manifest)
    html = (
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<title>Archify E2E visual review bundle</title>"
        "<style>body{font:16px system-ui;margin:2rem;max-width:80rem}"
        ".notice{padding:1rem;border:3px solid #9b5c00;background:#fff4d6}"
        "section{margin:2rem 0;padding:1rem;border:1px solid #bbb}</style></head><body>"
        "<h1>Archify E2E visual review bundle</h1>"
        "<p class=\"notice\"><strong>Human review not performed.</strong> "
        "Automated visual-check evidence is ready for external inspection; visual review remains pending.</p>"
        + "".join(sections)
        + "</body></html>\n"
    )
    _write_text(index_path, html)
    return {
        "status": "pending",
        "human_review_status": "not_performed",
        "manifest": _file_identity(manifest_path),
        "index": _file_identity(index_path),
    }


def _configuration(
    args: argparse.Namespace, output_root: Path, temp_root: Path, fixtures_root: Path
) -> dict[str, Any]:
    return {
        "archify_bin": args.archify_bin,
        "archify_root": args.archify_root,
        "archify_version_override": args.archify_version,
        "node_executable": args.node_executable,
        "chrome": args.chrome,
        "fixtures_root": str(fixtures_root),
        "discovery_mode": "explicit_bin" if args.archify_bin else "configured_root" if args.archify_root else "PATH",
        "quality": args.quality,
        "timeout_seconds": args.timeout_seconds,
        "output_root": str(output_root),
        "temp_root": str(temp_root),
    }


def _fixture_names(specs: Sequence[CaseSpec]) -> set[str]:
    return {
        name
        for spec in specs
        for name in (spec.source_fixture, spec.baseline_fixture)
        if isinstance(name, str)
    }


def _resolve_fixtures_root(args: argparse.Namespace, specs: Sequence[CaseSpec]) -> Path:
    candidates: list[Path] = []
    if args.fixtures_root:
        candidates.append(Path(args.fixtures_root).expanduser().resolve())
    elif args.archify_root:
        root = Path(args.archify_root).expanduser().resolve()
        candidates.extend((root / "examples", root / "archify" / "examples"))
    required = _fixture_names(specs)
    for candidate in candidates:
        if candidate.is_dir() and all((candidate / name).is_file() for name in required):
            return candidate.resolve()
    raise RunnerError(
        "public Archify examples were not found; pass --fixtures-root or an explicit --archify-root containing examples"
    )


def _validate_environment(args: argparse.Namespace, specs: Sequence[CaseSpec]) -> tuple[Path, Path, Path]:
    required_files = (FACADE, ADAPTER, SEMANTIC_PATCH, REQUEST_SCHEMA, RESULT_SCHEMA, PATCH_SCHEMA, MATRIX_SPEC)
    if not all(path.is_file() for path in required_files):
        raise RunnerError("Diagram Capability E2E contract files are incomplete")
    output_root = _storage_path(Path(args.output_root), "output root")
    temp_root = _storage_path(Path(args.temp_root), "temporary root")
    if output_root == temp_root or _is_within(output_root, temp_root) or _is_within(temp_root, output_root):
        raise RunnerError("output root and temporary root must be separate, non-nested directories")
    archify_root = Path(args.archify_root).expanduser().resolve() if args.archify_root else None
    if archify_root is not None and not archify_root.is_dir():
        raise RunnerError(f"configured Archify root is not a directory: {archify_root}")
    resolved_files: dict[str, Path] = {}
    for attribute, label in (
        ("archify_bin", "Archify executable"),
        ("node_executable", "Node executable"),
        ("chrome", "Chrome executable"),
    ):
        value = getattr(args, attribute)
        if value:
            resolved = Path(value).expanduser().resolve()
            if not resolved.is_file():
                raise RunnerError(f"configured {label} is not a file: {value}")
            resolved_files[attribute] = resolved
    args.archify_root = str(archify_root) if archify_root is not None else None
    for attribute, resolved in resolved_files.items():
        setattr(args, attribute, str(resolved))
    fixtures_root = _resolve_fixtures_root(args, specs)
    args.fixtures_root = str(fixtures_root)
    protected_roots = [fixtures_root]
    if archify_root is not None:
        protected_roots.append(archify_root)
    for candidate, label in ((output_root, "output root"), (temp_root, "temporary root")):
        for protected in protected_roots:
            if candidate == protected or _is_within(candidate, protected):
                raise RunnerError(f"{label} must not be inside read-only Archify inputs")
    return output_root, temp_root, fixtures_root


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        specs = _load_case_specs()
        output_root, temp_root, fixtures_root = _validate_environment(args, specs)
        validators, schemas = _load_validators()
        output_root.mkdir(parents=True, exist_ok=True)
        temp_root.mkdir(parents=True, exist_ok=True)
        run_dir = output_root / args.run_id
        run_temp = temp_root / args.run_id
        run_dir.mkdir(exist_ok=False)
        run_temp.mkdir(exist_ok=False)
        git_seed = Path(args.archify_root) if args.archify_root else fixtures_root
        git_before, git_before_porcelain = _capture_git_state(git_seed, run_temp)
    except (OSError, RunnerError) as exc:
        print(_stable_json({"status": "blocked", "error": str(exc)}), file=sys.stderr, end="")
        return 2

    started = datetime.now(timezone.utc).isoformat()
    cases: list[dict[str, Any]] = []
    for spec in specs:
        try:
            cases.append(_run_case(spec, args, run_dir, run_temp, fixtures_root, validators))
        except Exception as exc:
            cases.append(
                {
                    "case_id": spec.case_id,
                    "operation": spec.operation,
                    "diagram_type": spec.diagram_type,
                    "status": "fail",
                    "normalized_artifacts": [],
                    "checks": [],
                    "errors": [f"runner exception: {type(exc).__name__}: {exc}"],
                }
            )
    visual_manifest = _build_visual_manifest(cases)
    try:
        review_bundle = _write_review_bundle(run_dir, visual_manifest)
    except (OSError, RunnerError) as exc:
        review_bundle = {"status": "failed", "human_review_status": "not_performed", "error": str(exc)}
    try:
        git_after, git_after_porcelain = _capture_git_state(Path(git_before["repository_root"]), run_temp)
        git_unchanged = (
            git_before["repository_root"] == git_after["repository_root"]
            and git_before["head"] == git_after["head"]
            and git_before_porcelain == git_after_porcelain
        )
    except RunnerError as exc:
        git_after = {"status": "error", "error": str(exc)}
        git_unchanged = False
    passed = sum(case.get("status") == "pass" for case in cases)
    overall_pass = (
        passed == len(cases)
        and visual_manifest["status"] == "pass"
        and review_bundle["status"] == "pending"
        and git_unchanged
    )
    evidence = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "run_id": args.run_id,
        "status": "pass" if overall_pass else "fail",
        "started_at_utc": started,
        "ended_at_utc": datetime.now(timezone.utc).isoformat(),
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "python": platform.python_version(),
        },
        "configuration": _configuration(args, output_root, temp_root, fixtures_root),
        "contract": {
            "runner": _file_identity(RUNNER, trusted_windows_protected_source=True),
            "facade": _file_identity(FACADE, trusted_windows_protected_source=True),
            "adapter": _file_identity(ADAPTER, trusted_windows_protected_source=True),
            "semantic_patch": _file_identity(SEMANTIC_PATCH, trusted_windows_protected_source=True),
            "matrix_recipe": _file_identity(MATRIX_SPEC),
            "request_schema": _file_identity(REQUEST_SCHEMA),
            "request_schema_id": schemas["request"].get("$id"),
            "result_schema": _file_identity(RESULT_SCHEMA),
            "result_schema_id": schemas["result"].get("$id"),
            "patch_schema": _file_identity(PATCH_SCHEMA),
            "patch_schema_id": schemas["patch"].get("$id"),
        },
        "summary": {
            "total": len(cases),
            "passed": passed,
            "failed": len(cases) - passed,
            "matrix": {"deliver": 5, "compare": 1, "patch": 1, "total": 7},
        },
        "archify_repository": {
            "before": git_before,
            "after": git_after,
            "head_and_porcelain_unchanged": git_unchanged,
        },
        "visual_bundle": visual_manifest,
        "external_review_bundle": review_bundle,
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
                "visual_bundle": {
                    "status": visual_manifest["status"],
                    "normalized_artifact_count": visual_manifest["normalized_artifact_count"],
                    "human_review_status": "not_performed",
                },
                "evidence": evidence_identity,
            }
        ),
        end="",
    )
    return 0 if evidence["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
