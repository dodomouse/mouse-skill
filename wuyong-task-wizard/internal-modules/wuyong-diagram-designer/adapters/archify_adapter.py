#!/usr/bin/env python3
"""Thin, fail-closed adapter for the public Archify CLI contract.

The adapter deliberately treats Archify Typed IR and provider receipts as opaque
provider-owned data.  It validates only the stable process/receipt boundary that
mouse-skill needs in order to classify an invocation truthfully.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import stat
import struct
import sys
import time
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence


SUPPORTED_TYPES = frozenset({"architecture", "workflow", "sequence", "dataflow", "lifecycle"})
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
REQUIRED_COMMANDS = frozenset({"validate", "deliver", "visual-check"})
REQUIRED_CHECKS = frozenset(
    {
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
)
REQUIRED_OBJECTIVE_CHECKS = frozenset(
    {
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
)
MINIMUM_VERSION = (2, 15, 0)
MAXIMUM_VERSION_EXCLUSIVE = (3, 0, 0)
RECEIPT_SCHEMA_VERSION = 1
DEFAULT_CAPTURE_BYTES = 1_048_576
MAX_STDERR_SUMMARY_BYTES = 4096
MAX_EXPORT_SVG_BYTES = 32 * 1024 * 1024
MAX_EXPORT_PNG_BYTES = 64 * 1024 * 1024
MAX_VISUAL_CONTACT_SHEET_BYTES = 32 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXPECTED_CONTAINMENT_VIEWPORTS = frozenset(
    {
        (1440, 900, "light"),
        (1600, 1000, "light"),
        (1920, 1080, "light"),
        (2048, 1320, "light"),
    }
)
EXPECTED_SCREENSHOT_CAPTURES = frozenset(
    {
        (1440, 900, "light"),
        (1440, 900, "dark"),
        (2048, 1320, "light"),
        (2048, 1320, "dark"),
    }
)
SAFE_INHERITED_ENV_KEYS = frozenset(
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
SENSITIVE_ENV_KEY_RE = re.compile(
    r"(?:TOKEN|SECRET|PASSWORD|PASSWD|COOKIE|CREDENTIAL|PRIVATE[_-]?KEY|API[_-]?KEY)",
    re.IGNORECASE,
)
SENSITIVE_TEXT_RE = re.compile(
    r"(?i)\b(token|secret|password|passwd|cookie|credential|api[_-]?key)\b(\s*[:=]\s*)([^\s,;]+)|"
    r"\bbearer\s+[^\s,;]+"
)
BOUNDED_RUNNER_PATH = (
    Path(__file__).resolve().parents[3]
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
    / "bounded_subprocess.py"
)


def _load_bounded_runner() -> Any:
    name = "_wuyong_diagram_bounded_subprocess"
    spec = importlib.util.spec_from_file_location(name, BOUNDED_RUNNER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical bounded runner: {BOUNDED_RUNNER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


BOUNDED_RUNNER = _load_bounded_runner()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _strict_json_loads(value: str) -> Any:
    def reject_constant(constant: str) -> Any:
        raise json.JSONDecodeError(
            f"non-finite numeric constant {constant!r} is not valid RFC JSON",
            value,
            0,
        )

    return json.loads(value, parse_constant=reject_constant)


def _stat_identity(value: os.stat_result) -> tuple[int, int, int, int, int]:
    return (value.st_mode, value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)


def _read_stable_regular_file(
    path: Path,
    *,
    maximum_bytes: int,
) -> tuple[dict[str, Any], bytes, tuple[int, int, int, int, int]]:
    authored = path.lstat()
    if not stat.S_ISREG(authored.st_mode):
        raise OSError("evidence path must be a regular file")
    if authored.st_size > maximum_bytes:
        raise ValueError(f"evidence file exceeds the {maximum_bytes}-byte limit")
    with path.open("rb") as handle:
        opened_before = os.fstat(handle.fileno())
        if not stat.S_ISREG(opened_before.st_mode) or _stat_identity(opened_before) != _stat_identity(authored):
            raise OSError("evidence path was replaced before it was opened")
        payload = handle.read(maximum_bytes + 1)
        opened_after = os.fstat(handle.fileno())
    final = path.lstat()
    if (
        len(payload) != authored.st_size
        or len(payload) > maximum_bytes
        or _stat_identity(opened_after) != _stat_identity(authored)
        or _stat_identity(final) != _stat_identity(authored)
    ):
        raise OSError("evidence file changed while it was being read")
    resolved = path.resolve()
    identity = {
        "path": str(resolved),
        "bytes": len(payload),
        "sha256": _sha256_bytes(payload),
    }
    return identity, payload, _stat_identity(final)


IDENTITY_READ_CHUNK_BYTES = 1024 * 1024


def _read_stable_regular_file_identity(
    path: Path,
) -> tuple[dict[str, Any], tuple[int, int, int, int, int]]:
    """Hash one stable regular file without retaining its provider-owned payload."""

    authored = path.lstat()
    if not stat.S_ISREG(authored.st_mode):
        raise OSError("evidence path must be a regular file")
    digest = hashlib.sha256()
    bytes_read = 0
    remaining = authored.st_size
    with path.open("rb") as handle:
        opened_before = os.fstat(handle.fileno())
        if not stat.S_ISREG(opened_before.st_mode) or _stat_identity(opened_before) != _stat_identity(authored):
            raise OSError("evidence path was replaced before it was opened")
        while remaining:
            chunk = handle.read(min(IDENTITY_READ_CHUNK_BYTES, remaining))
            if not chunk:
                break
            bytes_read += len(chunk)
            remaining -= len(chunk)
            digest.update(chunk)
        trailing = handle.read(1)
        opened_after = os.fstat(handle.fileno())
    final = path.lstat()
    if (
        bytes_read != authored.st_size
        or bool(trailing)
        or _stat_identity(opened_after) != _stat_identity(authored)
        or _stat_identity(final) != _stat_identity(authored)
    ):
        raise OSError("evidence file changed while it was being read")
    identity = {
        "path": str(path.resolve()),
        "bytes": bytes_read,
        "sha256": digest.hexdigest(),
    }
    return identity, _stat_identity(final)


def _read_identity(path: Path) -> dict[str, Any]:
    identity, _ = _read_stable_regular_file_identity(path)
    return identity


def _paths_alias(left: Path, right: Path) -> bool:
    if os.path.normcase(str(left.resolve())) == os.path.normcase(str(right.resolve())):
        return True
    try:
        return left.exists() and right.exists() and os.path.samefile(left, right)
    except OSError:
        return False


def _identity_matches(identity: Mapping[str, Any], path: Path) -> bool:
    current = _read_identity(path)
    return current["bytes"] == identity.get("bytes") and current["sha256"] == identity.get("sha256")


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


def _delivery_binding(output: Path, *, maximum_bytes: int) -> dict[str, Any]:
    receipt_path = output.with_suffix(".receipt.json") if output.suffix else Path(f"{output}.receipt.json")
    if receipt_path.parent != output.parent or _paths_alias(receipt_path, output):
        raise ValueError("delivery receipt path is not a distinct adjacent sidecar")
    receipt_identity, receipt_payload, receipt_stat = _read_stable_regular_file(
        receipt_path,
        maximum_bytes=maximum_bytes,
    )
    try:
        delivery = _strict_json_loads(receipt_payload.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise ValueError(f"delivery receipt is not bounded strict JSON: {exc}") from exc
    if not isinstance(delivery, dict) or not (
        delivery.get("schemaVersion") == RECEIPT_SCHEMA_VERSION
        and delivery.get("ok") is True
        and delivery.get("command") == "deliver"
        and delivery.get("type") in SUPPORTED_TYPES
        and isinstance(delivery.get("input"), str)
        and Path(delivery["input"]).is_absolute()
        and isinstance(delivery.get("output"), str)
        and Path(delivery["output"]).resolve() == output
    ):
        raise ValueError("delivery receipt command, type, input, or output contract is invalid")
    artifact_identity, artifact_stat = _read_stable_regular_file_identity(output)
    artifact = delivery.get("artifact")
    if not (
        isinstance(artifact, dict)
        and artifact.get("bytes") == artifact_identity["bytes"]
        and artifact.get("sha256") == artifact_identity["sha256"]
    ):
        raise ValueError("delivery receipt does not bind the current HTML identity")
    source_path = Path(delivery["input"])
    source_identity, source_payload, source_stat = _read_stable_regular_file(
        source_path,
        maximum_bytes=maximum_bytes,
    )
    specification = delivery.get("specification")
    if not (
        isinstance(specification, dict)
        and specification.get("bytes") == source_identity["bytes"]
        and specification.get("sha256") == source_identity["sha256"]
    ):
        raise ValueError("delivery receipt does not bind the current Typed Source identity")
    try:
        typed_source = _strict_json_loads(source_payload.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise ValueError(f"delivery Typed Source is not bounded strict JSON: {exc}") from exc
    diagram_type = delivery["type"]
    node_collection = SEMANTIC_COLLECTIONS[diagram_type]
    edge_collection = RELATIONSHIP_COLLECTIONS[diagram_type]
    nodes = typed_source.get(node_collection) if isinstance(typed_source, dict) else None
    edges = typed_source.get(edge_collection) if isinstance(typed_source, dict) else None
    if not (
        isinstance(typed_source, dict)
        and typed_source.get("diagram_type") == diagram_type
        and isinstance(nodes, list)
        and isinstance(edges, list)
        and all(
            isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and bool(item["id"])
            and isinstance(item.get("label"), str)
            and bool(item["label"])
            for item in nodes
        )
        and len({item["id"] for item in nodes}) == len(nodes)
        and all(
            isinstance(item, dict)
            and isinstance(item.get("from"), str)
            and bool(item["from"])
            and isinstance(item.get("to"), str)
            and bool(item["to"])
            for item in edges
        )
    ):
        raise ValueError("delivery Typed Source semantic inventory shape is invalid")
    validation = delivery.get("validation")
    if not (
        isinstance(validation, dict)
        and type(validation.get("checksPassed")) is int
        and type(validation.get("checkCount")) is int
        and validation["checkCount"] > 0
        and validation["checksPassed"] == validation["checkCount"]
        and validation.get("compositionStatus") == "pass"
    ):
        raise ValueError("delivery validation envelope is not a passing projection source")
    validation_projection = {
        "checksPassed": validation["checksPassed"],
        "checkCount": validation["checkCount"],
        "compositionStatus": validation["compositionStatus"],
    }
    inventory = {
        "diagramType": diagram_type,
        "nodeCount": len(nodes),
        "edgeCount": len(edges),
        "criticalLabelCount": len(nodes)
        + sum(bool(_semantic_text(item.get("label"))) for item in edges),
        "nodeFingerprint": _semantic_fingerprint(
            [
                [_semantic_text(item.get("id"), 120), _semantic_text(item.get("label"))]
                for item in nodes
            ]
        ),
        "edgeFingerprint": _semantic_fingerprint(
            [
                [
                    str(index),
                    _semantic_text(item.get("id"), 120) if item.get("id") is not None else "",
                    _semantic_text(item.get("from"), 120),
                    _semantic_text(item.get("to"), 120),
                    _semantic_text(item.get("label")) if item.get("label") is not None else "",
                ]
                for index, item in enumerate(edges)
            ]
        ),
        "specification": {
            "file": source_path.name,
            "bytes": source_identity["bytes"],
            "sha256": source_identity["sha256"],
        },
    }
    return {
        "receipt_path": receipt_path,
        "receipt_identity": receipt_identity,
        "receipt_stat": receipt_stat,
        "delivery": delivery,
        "artifact_identity": artifact_identity,
        "artifact_stat": artifact_stat,
        "source_path": source_path,
        "source_identity": source_identity,
        "source_stat": source_stat,
        "validation_projection": validation_projection,
        "inventory": inventory,
    }


def _binding_unchanged(binding: Mapping[str, Any], output: Path) -> bool:
    paths = (
        (output, binding.get("artifact_identity"), binding.get("artifact_stat")),
        (Path(str(binding.get("receipt_path"))), binding.get("receipt_identity"), binding.get("receipt_stat")),
        (Path(str(binding.get("source_path"))), binding.get("source_identity"), binding.get("source_stat")),
    )
    for path, expected_identity, expected_stat in paths:
        if not isinstance(expected_identity, dict) or not isinstance(expected_stat, tuple):
            return False
        try:
            current_identity, current_stat = _read_stable_regular_file_identity(path)
        except (OSError, ValueError):
            return False
        if current_identity != expected_identity or current_stat != expected_stat:
            return False
    return True


def _read_export_output(path: Path, *, maximum_bytes: int) -> tuple[dict[str, Any], bytes]:
    identity, payload, _ = _read_stable_regular_file(path, maximum_bytes=maximum_bytes)
    return identity, payload


def _validate_standalone_svg(payload: bytes) -> None:
    try:
        text = payload.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError("SVG output is not strict UTF-8") from exc
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("SVG output must not declare a document type or entity")
    prefix = text.lstrip()
    prefix = re.sub(r"^<\?xml[^>]*>\s*", "", prefix, count=1, flags=re.IGNORECASE)
    if re.match(r"^<svg(?:\s|>)", prefix, flags=re.IGNORECASE) is None:
        raise ValueError("SVG output does not start with a standalone svg root")
    if re.search(r"</svg>\s*$", text, flags=re.IGNORECASE) is None:
        raise ValueError("SVG output does not end with its svg root")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError("SVG output is not well-formed XML") from exc
    local_name = str(root.tag).rsplit("}", 1)[-1]
    if local_name != "svg":
        raise ValueError("SVG output XML root is not svg")


def _validate_png(payload: bytes) -> None:
    if not payload.startswith(PNG_SIGNATURE):
        raise ValueError("PNG output signature is invalid")
    offset = len(PNG_SIGNATURE)
    chunk_index = 0
    saw_iend = False
    while offset < len(payload):
        if len(payload) - offset < 12:
            raise ValueError("PNG output contains a truncated chunk")
        length = struct.unpack(">I", payload[offset : offset + 4])[0]
        chunk_type = payload[offset + 4 : offset + 8]
        chunk_end = offset + 12 + length
        if chunk_end > len(payload):
            raise ValueError("PNG output contains a truncated chunk payload")
        chunk_payload = payload[offset + 8 : offset + 8 + length]
        expected_crc = struct.unpack(">I", payload[offset + 8 + length : chunk_end])[0]
        actual_crc = zlib.crc32(chunk_type + chunk_payload) & 0xFFFFFFFF
        if expected_crc != actual_crc:
            raise ValueError("PNG output contains a chunk CRC mismatch")
        if chunk_index == 0 and (chunk_type != b"IHDR" or length != 13):
            raise ValueError("PNG output does not start with a valid IHDR chunk")
        if chunk_type == b"IEND":
            if length != 0 or chunk_end != len(payload):
                raise ValueError("PNG output does not end with an empty IEND chunk")
            saw_iend = True
        elif saw_iend:
            raise ValueError("PNG output contains data after IEND")
        offset = chunk_end
        chunk_index += 1
    if chunk_index == 0 or not saw_iend:
        raise ValueError("PNG output is missing its IEND chunk")


def _prove_path_absent(path: Path) -> tuple[bool, str | None]:
    try:
        path.lstat()
    except FileNotFoundError:
        return True, None
    except OSError as exc:
        return False, f"could not establish output absence: {exc}"
    return False, "export output must be a new path"


def _cleanup_new_export_outputs(paths: Sequence[Path]) -> tuple[bool, str]:
    errors: list[str] = []
    removed: list[str] = []
    for output in paths[:2]:
        try:
            output.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            errors.append(f"{output}: pre-cleanup lstat failed: {exc}")
            continue
        try:
            output.unlink()
            removed.append(str(output))
        except OSError as exc:
            errors.append(f"{output}: exact-path unlink failed: {exc}")
    for output in paths[:2]:
        try:
            output.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            errors.append(f"{output}: cleanup verification failed: {exc}")
        else:
            errors.append(f"{output}: output remained after cleanup")
    detail = "; ".join(errors) if errors else f"removed {len(removed)} task-owned partial output(s)"
    return not errors, detail[:2048]


def _version_tuple(value: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"\s*(\d+)\.(\d+)(?:\.(\d+))?(?:[-+].*)?\s*", value)
    if match is None:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


def _version_supported(value: str) -> bool:
    parsed = _version_tuple(value)
    return parsed is not None and MINIMUM_VERSION <= parsed < MAXIMUM_VERSION_EXCLUSIVE


@dataclass(frozen=True)
class ArchifyConfig:
    """Machine-local adapter configuration, separate from DiagramRequest."""

    executable: str | None = None
    root: str | None = None
    version: str | None = None
    node_executable: str | None = None
    temp_root: str | None = None
    cwd: str | None = None
    timeout_seconds: float = 120.0
    probe_timeout_seconds: float = 20.0
    max_capture_bytes: int = DEFAULT_CAPTURE_BYTES
    environment: Mapping[str, str] | None = None


@dataclass(frozen=True)
class ProcessObservation:
    argv: tuple[str, ...]
    returncode: int | None
    stdout: str
    stderr: str
    stdout_sha256: str
    stderr_sha256: str
    stdout_bytes: int
    stderr_bytes: int
    stdout_truncated: bool
    stderr_truncated: bool
    timed_out: bool
    termination_reason: str
    launch_error: str | None
    stdout_decode_error: str | None
    duration_ms: int

    def evidence(self, phase: str) -> dict[str, Any]:
        return {
            "phase": phase,
            "argv": list(self.argv),
            "returncode": self.returncode,
            "timed_out": self.timed_out,
            "termination_reason": self.termination_reason,
            "launch_error": self.launch_error,
            "duration_ms": self.duration_ms,
            "stdout_sha256": self.stdout_sha256,
            "stderr_sha256": self.stderr_sha256,
            "stdout_bytes": self.stdout_bytes,
            "stderr_bytes": self.stderr_bytes,
            "stdout_truncated": self.stdout_truncated,
            "stderr_truncated": self.stderr_truncated,
            "stderr_summary": self.stderr,
            "receipt_error": self.stdout_decode_error,
        }


@dataclass(frozen=True)
class ResolvedLauncher:
    argv_prefix: tuple[str, ...]
    source: str
    entry_path: Path | None
    package_root: Path | None
    version: str | None
    version_source: str


class ArchifyAdapter:
    """Resolve, probe, invoke, and normalize the independent Archify engine."""

    def __init__(self, config: ArchifyConfig | None = None) -> None:
        self.config = config or ArchifyConfig()
        self._launcher: ResolvedLauncher | None = None
        self._probe: dict[str, Any] | None = None

    def _environment(self) -> dict[str, str]:
        env = {
            str(key): str(value)
            for key, value in os.environ.items()
            if key.upper() in SAFE_INHERITED_ENV_KEYS or key.upper().startswith("LC_")
        }
        if self.config.environment:
            for key, value in self.config.environment.items():
                normalized = str(key)
                if normalized.upper() in {"NODE_OPTIONS", "NODE_PATH"} or SENSITIVE_ENV_KEY_RE.search(normalized):
                    continue
                env[normalized] = str(value)
        if self.config.temp_root:
            temp_root = Path(self.config.temp_root).expanduser().resolve()
            temp_root.mkdir(parents=True, exist_ok=True)
            env["TEMP"] = str(temp_root)
            env["TMP"] = str(temp_root)
            env["ARCHIFY_TMPDIR"] = str(temp_root)
        return env

    def _redact_text(self, value: str) -> str:
        redacted = value
        sources: list[Mapping[str, str]] = [os.environ]
        if self.config.environment:
            sources.append(self.config.environment)
        sensitive_values = {
            str(item)
            for source in sources
            for key, item in source.items()
            if SENSITIVE_ENV_KEY_RE.search(str(key)) and len(str(item)) >= 4
        }
        for sensitive in sorted(sensitive_values, key=len, reverse=True):
            redacted = redacted.replace(sensitive, "[REDACTED]")

        def replace_secret(match: re.Match[str]) -> str:
            if match.group(1) is None:
                return "Bearer [REDACTED]"
            return f"{match.group(1)}{match.group(2)}[REDACTED]"

        return SENSITIVE_TEXT_RE.sub(replace_secret, redacted)

    def _which(self, name: str, env: Mapping[str, str]) -> str | None:
        return shutil.which(name, path=env.get("PATH"))

    def _package_metadata(self, root: Path) -> tuple[str | None, str | None]:
        package_path = root / "package.json"
        try:
            payload = _strict_json_loads(package_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, None
        if payload.get("name") != "archify":
            return None, None
        version = payload.get("version")
        bin_value = payload.get("bin")
        if isinstance(bin_value, dict):
            entry = bin_value.get("archify")
        elif isinstance(bin_value, str):
            entry = bin_value
        else:
            entry = None
        return (str(version) if isinstance(version, str) else None, str(entry) if isinstance(entry, str) else None)

    def _root_candidates(self, value: str) -> list[Path]:
        root = Path(value).expanduser().resolve()
        candidates = [root]
        nested = root / "archify"
        if nested != root:
            candidates.append(nested)
        return candidates

    def _public_bin_entry(self, package_root: Path, bin_entry: str) -> Path | None:
        """Resolve a package.json bin entry without permitting root escape."""

        root = package_root.resolve()
        entry = (root / bin_entry).resolve()
        try:
            entry.relative_to(root)
        except ValueError:
            return None
        return entry if entry.is_file() else None

    def _launcher_from_entry(
        self,
        value: str,
        *,
        source: str,
        env: Mapping[str, str],
        package_root: Path | None = None,
    ) -> ResolvedLauncher | None:
        raw = Path(value).expanduser()
        if raw.exists():
            entry = raw.resolve()
        else:
            found = self._which(value, env)
            if found is None:
                return None
            entry = Path(found).resolve()
        if not entry.is_file():
            return None
        suffix = entry.suffix.casefold()
        if suffix in {".cmd", ".bat"}:
            # Never execute a batch shim.  A standard Windows npm global
            # installation places the public package beside the shim under
            # node_modules/archify; resolve its package.json `bin` entry and
            # continue with that real file instead of parsing shell text.
            package_candidates = (
                entry.parent / "node_modules" / "archify",
                entry.parent.parent / "node_modules" / "archify",
            )
            for candidate in package_candidates:
                _, bin_entry = self._package_metadata(candidate)
                if not bin_entry:
                    continue
                public_entry = self._public_bin_entry(candidate, bin_entry)
                if public_entry is None:
                    continue
                if public_entry == entry:
                    continue
                launcher = self._launcher_from_entry(
                    str(public_entry),
                    source=source,
                    env=env,
                    package_root=candidate.resolve(),
                )
                if launcher is not None:
                    return launcher
            return None
        if suffix in {".mjs", ".js", ".cjs"}:
            node = self.config.node_executable or env.get("ARCHIFY_NODE") or self._which("node", env)
            if not node:
                return None
            prefix = (str(Path(node).resolve()), str(entry))
        elif suffix == ".py":
            # Supported for deterministic test doubles and local adapters.
            prefix = (sys.executable, str(entry))
        else:
            prefix = (str(entry),)

        discovered_root = package_root
        if discovered_root is not None:
            _, declared_bin = self._package_metadata(discovered_root)
            declared_entry = (
                self._public_bin_entry(discovered_root, declared_bin) if declared_bin else None
            )
            if declared_entry != entry:
                return None
        else:
            for candidate in (entry.parent, entry.parent.parent, entry.parent.parent.parent):
                version, bin_entry = self._package_metadata(candidate)
                declared_entry = self._public_bin_entry(candidate, bin_entry) if bin_entry else None
                if version and declared_entry == entry:
                    discovered_root = candidate
                    break
        metadata_version = None
        if discovered_root is not None:
            metadata_version, _ = self._package_metadata(discovered_root)
        configured_version = self.config.version or env.get("ARCHIFY_VERSION")
        return ResolvedLauncher(
            argv_prefix=prefix,
            source=source,
            entry_path=entry,
            package_root=discovered_root,
            version=configured_version or metadata_version,
            version_source=(
                "configured"
                if configured_version
                else "package_metadata"
                if metadata_version
                else "unknown"
            ),
        )

    def resolve(self) -> tuple[ResolvedLauncher | None, str | None]:
        """Resolve a single launcher path without interpreting shell text."""

        if self._launcher is not None:
            return self._launcher, None
        env = self._environment()
        candidates: list[tuple[str, str]] = []
        if self.config.executable:
            candidates.append((self.config.executable, "explicit"))
        elif env.get("ARCHIFY_BIN"):
            candidates.append((env["ARCHIFY_BIN"], "ARCHIFY_BIN"))

        for value, source in candidates:
            launcher = self._launcher_from_entry(value, source=source, env=env)
            if launcher is not None:
                self._launcher = launcher
                return launcher, None

        root_value = self.config.root or env.get("ARCHIFY_ROOT")
        if root_value:
            for root in self._root_candidates(root_value):
                version, bin_entry = self._package_metadata(root)
                if not bin_entry:
                    continue
                entry = self._public_bin_entry(root, bin_entry)
                if entry is None:
                    continue
                launcher = self._launcher_from_entry(
                    str(entry), source="ARCHIFY_ROOT" if not self.config.root else "explicit_root", env=env, package_root=root
                )
                if launcher is not None:
                    self._launcher = launcher
                    return launcher, None

        if not candidates:
            path_entry = self._which("archify", env)
            if path_entry:
                launcher = self._launcher_from_entry(path_entry, source="PATH", env=env)
                if launcher is not None:
                    self._launcher = launcher
                    return launcher, None

        if candidates:
            return None, "configured Archify launcher is missing, unsupported, or requires a shell shim"
        if root_value:
            return None, "ARCHIFY_ROOT does not expose public package metadata and an archify bin entry"
        return None, "Archify was not found via explicit executable, ARCHIFY_BIN, PATH, or ARCHIFY_ROOT"

    def run_process(self, argv: Sequence[str], *, timeout_seconds: float | None = None) -> ProcessObservation:
        started = time.monotonic()
        argv_values = tuple(str(item) for item in argv)
        requested_timeout = self.config.timeout_seconds if timeout_seconds is None else timeout_seconds
        try:
            timeout = float(requested_timeout)
            capture_limit = int(self.config.max_capture_bytes)
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError("timeout must be a positive finite number")
            if capture_limit <= 0:
                raise ValueError("max_capture_bytes must be a positive integer")
            env = self._environment()
        except (OSError, TypeError, ValueError) as exc:
            message = self._redact_text(f"invalid process configuration: {exc}")
            return ProcessObservation(
                argv=argv_values,
                returncode=None,
                stdout="",
                stderr="",
                stdout_sha256=_sha256_bytes(b""),
                stderr_sha256=_sha256_bytes(b""),
                stdout_bytes=0,
                stderr_bytes=0,
                stdout_truncated=False,
                stderr_truncated=False,
                timed_out=False,
                termination_reason="invalid_configuration",
                launch_error=message,
                stdout_decode_error=None,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        try:
            completed = BOUNDED_RUNNER.run_bounded_streams(
                argv_values,
                cwd=Path(self.config.cwd).resolve() if self.config.cwd else Path.cwd(),
                env=env,
                timeout_seconds=timeout,
                max_stdout_bytes=capture_limit,
                max_stderr_bytes=capture_limit,
            )
            try:
                stdout = completed.stdout.decode("utf-8", errors="strict")
                stdout_decode_error = None
            except UnicodeDecodeError:
                stdout = ""
                stdout_decode_error = "process stdout is not valid UTF-8"
            stderr = self._redact_text(completed.stderr.decode("utf-8", errors="replace"))
            stderr = stderr.encode("utf-8")[:MAX_STDERR_SUMMARY_BYTES].decode(
                "utf-8", errors="replace"
            )
            return ProcessObservation(
                argv=argv_values,
                returncode=None if completed.timed_out else completed.returncode,
                stdout=stdout,
                stderr=stderr,
                stdout_sha256=completed.stdout_sha256,
                stderr_sha256=completed.stderr_sha256,
                stdout_bytes=completed.stdout_bytes,
                stderr_bytes=completed.stderr_bytes,
                stdout_truncated=completed.stdout_truncated,
                stderr_truncated=completed.stderr_truncated,
                timed_out=completed.timed_out,
                termination_reason=completed.termination_reason,
                launch_error=None,
                stdout_decode_error=stdout_decode_error,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        except (OSError, BOUNDED_RUNNER.BoundedSubprocessError) as exc:
            message = self._redact_text(str(exc))
            return ProcessObservation(
                argv=argv_values,
                returncode=None,
                stdout="",
                stderr="",
                stdout_sha256=_sha256_bytes(b""),
                stderr_sha256=_sha256_bytes(b""),
                stdout_bytes=0,
                stderr_bytes=0,
                stdout_truncated=False,
                stderr_truncated=False,
                timed_out=False,
                termination_reason="runner_error",
                launch_error=message,
                stdout_decode_error=None,
                duration_ms=round((time.monotonic() - started) * 1000),
            )

    def _commands_from_help(self, text: str) -> set[str]:
        return set(re.findall(r"^\s*archify\s+([a-z][a-z-]*)\b", text, flags=re.MULTILINE))

    def _types_from_help(self, text: str) -> set[str]:
        marker = re.search(r"^Types:\s*$([\s\S]*)", text, flags=re.MULTILINE)
        if marker is None:
            return set()
        first_nonempty = next((line.strip() for line in marker.group(1).splitlines() if line.strip()), "")
        return {item.strip() for item in first_nonempty.split(",") if item.strip()}

    def probe(
        self,
        *,
        required_commands: Sequence[str] = tuple(REQUIRED_COMMANDS),
        required_types: Sequence[str] = tuple(SUPPORTED_TYPES),
    ) -> dict[str, Any]:
        if self._probe is not None:
            commands = set(self._probe.get("capabilities", {}).get("commands", []))
            types = set(self._probe.get("capabilities", {}).get("types", []))
            if set(required_commands) <= commands and set(required_types) <= types:
                return self._probe

        launcher, error = self.resolve()
        if launcher is None:
            return {
                "status": "UNAVAILABLE",
                "available": False,
                "reason": error,
                "version": None,
                "version_source": "unknown",
                "capabilities": {"commands": [], "types": []},
                "observations": [],
            }

        help_observation = self.run_process(
            [*launcher.argv_prefix, "--help"], timeout_seconds=self.config.probe_timeout_seconds
        )
        doctor_observation = self.run_process(
            [*launcher.argv_prefix, "doctor"], timeout_seconds=self.config.probe_timeout_seconds
        )
        observations = [
            help_observation.evidence("help"),
            doctor_observation.evidence("doctor"),
        ]
        if (
            help_observation.launch_error
            or help_observation.stdout_decode_error
            or help_observation.timed_out
            or help_observation.stdout_truncated
            or help_observation.stderr_truncated
            or help_observation.returncode != 0
            or doctor_observation.launch_error
            or doctor_observation.stdout_decode_error
            or doctor_observation.timed_out
            or doctor_observation.stdout_truncated
            or doctor_observation.stderr_truncated
            or doctor_observation.returncode != 0
        ):
            return {
                "status": "UNAVAILABLE",
                "available": False,
                "reason": "Archify help or doctor did not complete successfully",
                "version": launcher.version,
                "version_source": launcher.version_source,
                "launcher_source": launcher.source,
                "capabilities": {"commands": [], "types": []},
                "observations": observations,
            }

        commands = self._commands_from_help(help_observation.stdout)
        types = self._types_from_help(help_observation.stdout)
        if launcher.version is None or not _version_supported(launcher.version):
            return {
                "status": "VERSION_UNSUPPORTED",
                "available": False,
                "reason": "Archify version is unknown or outside the supported >=2.15.0,<3.0.0 contract",
                "version": launcher.version,
                "version_source": launcher.version_source,
                "launcher_source": launcher.source,
                "capabilities": {"commands": sorted(commands), "types": sorted(types)},
                "observations": observations,
            }
        missing_commands = sorted(set(required_commands) - commands)
        missing_types = sorted(set(required_types) - types)
        if missing_commands or missing_types:
            return {
                "status": "CAPABILITY_UNSUPPORTED",
                "available": False,
                "reason": "required public CLI command or diagram type is missing",
                "version": launcher.version,
                "version_source": launcher.version_source,
                "launcher_source": launcher.source,
                "capabilities": {"commands": sorted(commands), "types": sorted(types)},
                "missing_commands": missing_commands,
                "missing_types": missing_types,
                "observations": observations,
            }
        result = {
            "status": "AVAILABLE",
            "available": True,
            "reason": None,
            "version": launcher.version,
            "version_source": launcher.version_source,
            "launcher_source": launcher.source,
            "capabilities": {"commands": sorted(commands), "types": sorted(types)},
            "observations": observations,
        }
        self._probe = result
        return result

    def _require_launcher(self) -> ResolvedLauncher:
        launcher, error = self.resolve()
        if launcher is None:
            raise RuntimeError(error or "Archify launcher is unavailable")
        return launcher

    def _receipt(
        self,
        observation: ProcessObservation,
        *,
        expected_command: str,
        expected_type: str | None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if observation.launch_error:
            return None, f"process launch failed: {observation.launch_error}"
        if observation.timed_out:
            return None, "process timed out"
        if observation.stdout_truncated or observation.stderr_truncated:
            return None, "process output exceeded the bounded capture limit"
        if observation.stdout_decode_error:
            return None, observation.stdout_decode_error
        try:
            receipt = _strict_json_loads(observation.stdout.strip())
        except (ValueError, TypeError) as exc:
            return None, f"stdout is not exactly one JSON receipt: {exc}"
        if not isinstance(receipt, dict):
            return None, "receipt must be a JSON object"
        if receipt.get("schemaVersion") != RECEIPT_SCHEMA_VERSION:
            return None, "receipt schemaVersion is unsupported"
        if receipt.get("command") != expected_command:
            return None, "receipt command does not match the invocation"
        if expected_type is not None and receipt.get("type") != expected_type:
            return None, "receipt type does not match the invocation"
        if not isinstance(receipt.get("ok"), bool):
            return None, "receipt ok must be boolean"
        exit_success = observation.returncode == 0
        if exit_success != receipt["ok"]:
            return None, "process exit code and receipt ok disagree"
        return receipt, None

    def _normalize_diagnostics(self, receipt: Mapping[str, Any], phase: str) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        raw = receipt.get("diagnostics")
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                normalized.append(
                    {
                        "phase": phase,
                        "code": str(item.get("code") or f"{phase}/unclassified"),
                        "severity": str(item.get("severity") or "error"),
                        "message": str(item.get("message") or receipt.get("error") or "Archify failed"),
                        "subject": item.get("subject") if isinstance(item.get("subject"), dict) else {},
                        "evidence": item.get("evidence") if isinstance(item.get("evidence"), dict) else {},
                        "supported_fixes": [str(value) for value in item.get("supportedFixes", [])]
                        if isinstance(item.get("supportedFixes"), list)
                        else [],
                        "engine_details": item,
                    }
                )
        if not normalized and receipt.get("ok") is False:
            normalized.append(
                {
                    "phase": phase,
                    "code": f"{phase}/unclassified",
                    "severity": "error",
                    "message": str(receipt.get("error") or "Archify failed"),
                    "subject": {},
                    "evidence": {},
                    "supported_fixes": [],
                    "engine_details": receipt,
                }
            )
        return normalized

    def _phase_result(
        self,
        phase: str,
        observation: ProcessObservation,
        receipt: dict[str, Any] | None,
        receipt_error: str | None,
    ) -> dict[str, Any]:
        result = observation.evidence(phase)
        result["receipt"] = {
            "valid": receipt_error is None,
            "schema_version": receipt.get("schemaVersion") if receipt else None,
            "command": receipt.get("command") if receipt else None,
            "ok": receipt.get("ok") if receipt else None,
            "sha256": observation.stdout_sha256,
            "raw": receipt or {},
        }
        result["status"] = "pass" if receipt and receipt.get("ok") is True else "fail"
        result["receipt_error"] = receipt_error
        result["diagnostics"] = self._normalize_diagnostics(receipt or {}, phase)
        return result

    def _base_argv(self, command: str) -> list[str]:
        launcher = self._require_launcher()
        return [*launcher.argv_prefix, command]

    def validate(
        self,
        diagram_type: str,
        input_path: str | Path,
        *,
        quality: str = "showcase",
        repo_root: str | Path | None = None,
    ) -> dict[str, Any]:
        if diagram_type not in SUPPORTED_TYPES:
            return {"status": "CAPABILITY_UNSUPPORTED", "reason": f"unsupported Archify type: {diagram_type}"}
        if repo_root is not None and diagram_type != "architecture":
            return {"status": "CAPABILITY_UNSUPPORTED", "reason": "--repo-root is architecture-only"}
        source = Path(input_path).resolve()
        try:
            source_identity = _read_identity(source)
        except OSError as exc:
            return {"status": "INVOCATION_FAILED", "reason": f"validation source could not be read: {exc}"}
        argv = [*self._base_argv("validate"), diagram_type, str(source), "--quality", quality, "--json"]
        if repo_root is not None:
            argv.extend(["--repo-root", str(Path(repo_root).resolve())])
        observation = self.run_process(argv)
        receipt, error = self._receipt(observation, expected_command="validate", expected_type=diagram_type)
        phase = self._phase_result("validate", observation, receipt, error)
        try:
            source_unchanged = _identity_matches(source_identity, source)
        except OSError:
            source_unchanged = False
        if not source_unchanged:
            phase["status"] = "fail"
            phase["receipt_error"] = "Archify mutated the validation source"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        if error:
            return {"status": "INVOCATION_FAILED", "reason": error, "phase": phase}
        if receipt and receipt.get("ok") is False:
            return {"status": "VALIDATION_FAILED", "reason": str(receipt.get("error") or "validation failed"), "phase": phase}
        checks = receipt.get("checks") if receipt else None
        composition = receipt.get("composition") if receipt else None
        check_names = {str(item.get("name")) for item in checks or [] if isinstance(item, dict)}
        checks_ok = isinstance(checks, list) and all(isinstance(item, dict) and item.get("ok") is True for item in checks)
        summary = composition.get("summary") if isinstance(composition, dict) else None
        valid_success = (
            checks_ok
            and REQUIRED_CHECKS <= check_names
            and isinstance(composition, dict)
            and composition.get("profile") == quality
            and composition.get("status") == "pass"
            and isinstance(summary, dict)
            and summary.get("errors") == 0
            and (quality != "showcase" or summary.get("warnings") == 0)
        )
        if not valid_success:
            phase["receipt_error"] = "success receipt does not satisfy the required validation contract"
            phase["status"] = "fail"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        return {"status": "SUCCESS", "phase": phase, "artifacts": [], "diagnostics": []}

    def deliver(
        self,
        diagram_type: str,
        input_path: str | Path,
        output_path: str | Path,
        *,
        quality: str = "showcase",
        repo_root: str | Path | None = None,
    ) -> dict[str, Any]:
        if diagram_type not in SUPPORTED_TYPES:
            return {"status": "CAPABILITY_UNSUPPORTED", "reason": f"unsupported Archify type: {diagram_type}"}
        if repo_root is not None and diagram_type != "architecture":
            return {"status": "CAPABILITY_UNSUPPORTED", "reason": "--repo-root is architecture-only"}
        source = Path(input_path).resolve()
        output = Path(output_path).resolve()
        receipt_path = output.with_suffix(".receipt.json") if output.suffix else Path(f"{output}.receipt.json")
        if _paths_alias(source, output):
            return {"status": "INVOCATION_FAILED", "reason": "delivery output must not alias the source"}
        if _paths_alias(receipt_path, source) or _paths_alias(receipt_path, output):
            return {
                "status": "INVOCATION_FAILED",
                "reason": "delivery HTML, receipt sidecar, and source paths must be distinct",
            }
        try:
            source_identity = _read_identity(source)
        except OSError as exc:
            return {"status": "INVOCATION_FAILED", "reason": f"delivery source could not be read: {exc}"}
        argv = [*self._base_argv("deliver"), diagram_type, str(source), str(output), "--quality", quality, "--json"]
        if repo_root is not None:
            argv.extend(["--repo-root", str(Path(repo_root).resolve())])
        observation = self.run_process(argv)
        receipt, error = self._receipt(observation, expected_command="deliver", expected_type=diagram_type)
        phase = self._phase_result("deliver", observation, receipt, error)
        try:
            source_unchanged = _identity_matches(source_identity, source)
        except OSError:
            source_unchanged = False
        if not source_unchanged:
            phase["status"] = "fail"
            phase["receipt_error"] = "Archify mutated the delivery source"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        if error:
            return {"status": "INVOCATION_FAILED", "reason": error, "phase": phase}
        if receipt and receipt.get("ok") is False:
            return {"status": "DELIVERY_FAILED", "reason": str(receipt.get("error") or "delivery failed"), "phase": phase}
        try:
            artifact_identity = _read_identity(output)
            if receipt_path.parent != output.parent:
                raise OSError("delivery receipt path escapes the artifact directory")
            receipt_identity, receipt_payload, _ = _read_stable_regular_file(
                receipt_path,
                maximum_bytes=self.config.max_capture_bytes + 1024,
            )
            sidecar_receipt = _strict_json_loads(receipt_payload.decode("utf-8"))
        except OSError as exc:
            phase["status"] = "fail"
            phase["receipt_error"] = f"delivered artifact or receipt identity could not be recomputed: {exc}"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        except (UnicodeError, ValueError) as exc:
            phase["status"] = "fail"
            phase["receipt_error"] = f"delivery receipt sidecar is not bounded strict JSON: {exc}"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        specification = receipt.get("specification") if receipt else None
        artifact = receipt.get("artifact") if receipt else None
        validation = receipt.get("validation") if receipt else None
        output_matches = receipt and Path(str(receipt.get("output"))).resolve() == output
        input_matches = receipt and Path(str(receipt.get("input"))).resolve() == source
        identity_matches = (
            isinstance(specification, dict)
            and specification.get("sha256") == source_identity["sha256"]
            and specification.get("bytes") == source_identity["bytes"]
            and isinstance(artifact, dict)
            and artifact.get("sha256") == artifact_identity["sha256"]
            and artifact.get("bytes") == artifact_identity["bytes"]
        )
        validation_ok = (
            isinstance(validation, dict)
            and isinstance(validation.get("checksPassed"), int)
            and isinstance(validation.get("checkCount"), int)
            and validation.get("checksPassed") == validation.get("checkCount")
            and validation.get("checkCount") >= len(REQUIRED_CHECKS)
            and validation.get("compositionProfile") == quality
            and validation.get("compositionStatus") == "pass"
            and validation.get("errors") == 0
            and (quality != "showcase" or validation.get("warnings") == 0)
        )
        sidecar_matches = (
            sidecar_receipt == receipt
            and receipt_identity["sha256"] == observation.stdout_sha256
        )
        if not (input_matches and output_matches and identity_matches and validation_ok and sidecar_matches):
            phase["status"] = "fail"
            phase["receipt_error"] = (
                "success receipt input/output, digest, byte count, validation summary, or adjacent sidecar did not match"
            )
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        return {
            "status": "SUCCESS",
            "phase": phase,
            "artifacts": [
                {"role": "diagram_html", "media_type": "text/html", **artifact_identity},
                {"role": "delivery_receipt", "media_type": "application/json", **receipt_identity},
            ],
            "diagnostics": [],
        }

    def export(
        self,
        artifact_path: str | Path,
        svg_path: str | Path,
        png_path: str | Path,
        *,
        theme: str = "dark",
    ) -> dict[str, Any]:
        """Export one delivered HTML through Archify's public headless export CLI."""

        artifact = Path(artifact_path).resolve()
        svg = Path(svg_path).resolve()
        png = Path(png_path).resolve()
        if theme not in {"light", "dark"}:
            return {"status": "INVOCATION_FAILED", "reason": "export theme must be light or dark"}
        if svg.suffix.casefold() != ".svg" or png.suffix.casefold() != ".png":
            return {"status": "INVOCATION_FAILED", "reason": "export outputs must end with .svg and .png"}
        outputs = (svg, png)
        if _paths_alias(svg, png) or any(_paths_alias(artifact, output) for output in outputs):
            return {"status": "INVOCATION_FAILED", "reason": "export input, SVG, and PNG paths must be distinct"}
        for output in outputs:
            absent, absence_error = _prove_path_absent(output)
            if not absent:
                return {"status": "INVOCATION_FAILED", "reason": str(absence_error)}
        try:
            artifact_identity = _read_identity(artifact)
        except OSError as exc:
            return {"status": "INVOCATION_FAILED", "reason": f"export artifact could not be read: {exc}"}

        argv = [
            *self._base_argv("export"),
            str(artifact),
            "--svg",
            str(svg),
            "--png",
            str(png),
            "--theme",
            theme,
            "--json",
        ]
        observation = self.run_process(argv)
        receipt, error = self._receipt(observation, expected_command="export", expected_type=None)
        phase = self._phase_result("export", observation, receipt, error)

        def failed(status: str, reason: str) -> dict[str, Any]:
            cleanup_ok, cleanup_detail = _cleanup_new_export_outputs(outputs)
            if not cleanup_ok:
                cleanup_error = f"export partial-output cleanup failed: {cleanup_detail}"
                phase["status"] = "fail"
                phase["receipt_error"] = cleanup_error
                return {
                    "status": "INVOCATION_FAILED",
                    "reason": f"{reason}; {cleanup_error}",
                    "phase": phase,
                }
            return {"status": status, "reason": reason, "phase": phase}

        try:
            artifact_unchanged = _identity_matches(artifact_identity, artifact)
        except OSError:
            artifact_unchanged = False
        if not artifact_unchanged:
            phase["status"] = "fail"
            phase["receipt_error"] = "Archify export mutated the delivered HTML"
            return failed("INVOCATION_FAILED", phase["receipt_error"])
        if error:
            return failed("INVOCATION_FAILED", error)
        if receipt and receipt.get("ok") is False:
            failure = receipt.get("error")
            reason = failure.get("message") if isinstance(failure, dict) else failure
            return failed("EXPORT_FAILED", str(reason or "export failed"))

        try:
            svg_identity, svg_payload = _read_export_output(svg, maximum_bytes=MAX_EXPORT_SVG_BYTES)
            png_identity, png_payload = _read_export_output(png, maximum_bytes=MAX_EXPORT_PNG_BYTES)
            _validate_standalone_svg(svg_payload)
            _validate_png(png_payload)
        except (OSError, ValueError) as exc:
            phase["status"] = "fail"
            phase["receipt_error"] = f"export output format or identity verification failed: {exc}"
            return failed("INVOCATION_FAILED", phase["receipt_error"])
        artifact_receipt = receipt.get("artifact") if receipt else None
        output_receipts = receipt.get("outputs") if receipt else None
        chrome = receipt.get("chrome") if receipt else None
        expected_outputs = {"svg": (svg, svg_identity), "png": (png, png_identity)}
        outputs_match = isinstance(output_receipts, dict) and set(output_receipts) == set(expected_outputs)
        if outputs_match:
            for name, (expected_path, expected_identity) in expected_outputs.items():
                evidence = output_receipts.get(name)
                if not (
                    isinstance(evidence, dict)
                    and Path(str(evidence.get("path"))).resolve() == expected_path
                    and evidence.get("bytes") == expected_identity["bytes"]
                    and evidence.get("sha256") == expected_identity["sha256"]
                ):
                    outputs_match = False
                    break
        valid_success = (
            receipt.get("status") == "pass"
            and receipt.get("theme") == theme
            and receipt.get("inputUnchanged") is True
            and isinstance(artifact_receipt, dict)
            and Path(str(artifact_receipt.get("path"))).resolve() == artifact
            and artifact_receipt.get("bytes") == artifact_identity["bytes"]
            and artifact_receipt.get("sha256") == artifact_identity["sha256"]
            and outputs_match
            and isinstance(chrome, dict)
            and chrome.get("status") == "available"
        )
        if not valid_success:
            phase["status"] = "fail"
            phase["receipt_error"] = "export receipt did not bind the HTML, SVG, PNG, theme, and output identities"
            return failed("INVOCATION_FAILED", phase["receipt_error"])
        return {
            "status": "SUCCESS",
            "phase": phase,
            "artifacts": [
                {"role": "diagram_svg", "media_type": "image/svg+xml", **svg_identity},
                {"role": "diagram_png", "media_type": "image/png", **png_identity},
            ],
            "diagnostics": [],
        }

    def visual_check(self, output_path: str | Path) -> dict[str, Any]:
        output = Path(output_path).resolve()
        try:
            delivery_binding = _delivery_binding(
                output,
                maximum_bytes=self.config.max_capture_bytes + 1024,
            )
            artifact_identity = delivery_binding["artifact_identity"]
        except (OSError, UnicodeError, ValueError) as exc:
            return {
                "status": "INVOCATION_FAILED",
                "reason": f"visual-check delivery evidence could not be bound: {exc}",
            }
        argv = [*self._base_argv("visual-check"), str(output), "--json"]
        observation = self.run_process(argv)
        receipt, error = self._receipt(observation, expected_command="visual-check", expected_type=None)
        phase = self._phase_result("visual-check", observation, receipt, error)
        if not _binding_unchanged(delivery_binding, output):
            phase["status"] = "fail"
            phase["receipt_error"] = "Archify visual-check mutated or replaced delivery-bound evidence"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        if error:
            return {"status": "INVOCATION_FAILED", "reason": error, "phase": phase}
        if receipt and receipt.get("ok") is False:
            if observation.returncode == 2 or receipt.get("status") == "skipped":
                return {
                    "status": "VISUAL_CHECK_FAILED",
                    "reason": str(receipt.get("error") or "visual-check skipped"),
                    "phase": phase,
                }
            return {"status": "VISUAL_CHECK_FAILED", "reason": str(receipt.get("error") or "visual-check failed"), "phase": phase}
        artifact = receipt.get("artifact") if receipt else None
        containment = receipt.get("containment") if receipt else None
        captures = receipt.get("captures") if receipt else None
        screenshots = captures.get("screenshots") if isinstance(captures, dict) else None
        contact_sheet = captures.get("contactSheet") if isinstance(captures, dict) else None
        contact_evidence = captures.get("contactSheetEvidence") if isinstance(captures, dict) else None
        sidecars = receipt.get("sidecars") if receipt else None
        objective = receipt.get("objectiveChecks") if receipt else None
        objective_checks = objective.get("checks") if isinstance(objective, dict) else None
        objective_ids = {
            str(item.get("id"))
            for item in objective_checks or []
            if isinstance(item, dict) and item.get("status") == "pass"
        }
        diagnostics = receipt.get("diagnostics") if receipt else None
        artifact_checks = receipt.get("artifactChecks") if receipt else None
        artifact_inventory = artifact_checks.get("inventory") if isinstance(artifact_checks, dict) else None
        inventory_specification = (
            artifact_inventory.get("specification") if isinstance(artifact_inventory, dict) else None
        )
        expected_inventory = delivery_binding["inventory"]
        semantic_rows = [
            item
            for item in objective_checks or []
            if isinstance(item, dict) and item.get("id") == "semantic-inventory"
        ]
        semantic_observed = semantic_rows[0].get("observed") if len(semantic_rows) == 1 else None
        valid_artifact_binding = (
            isinstance(artifact_checks, dict)
            and set(artifact_checks) == {"status", "source", "validation", "inventory"}
            and artifact_checks.get("status") == "bound-pass"
            and artifact_checks.get("source") == Path(delivery_binding["receipt_path"]).name
            and artifact_checks.get("validation") == delivery_binding["validation_projection"]
            and isinstance(artifact_inventory, dict)
            and set(artifact_inventory)
            == {
                "diagramType",
                "nodeCount",
                "edgeCount",
                "criticalLabelCount",
                "nodeFingerprint",
                "edgeFingerprint",
                "specification",
            }
            and isinstance(artifact_inventory.get("diagramType"), str)
            and type(artifact_inventory.get("nodeCount")) is int
            and type(artifact_inventory.get("edgeCount")) is int
            and type(artifact_inventory.get("criticalLabelCount")) is int
            and artifact_inventory == expected_inventory
            and isinstance(inventory_specification, dict)
            and set(inventory_specification) == {"file", "bytes", "sha256"}
            and inventory_specification.get("file") == Path(delivery_binding["source_path"]).name
            and inventory_specification.get("bytes") == delivery_binding["source_identity"]["bytes"]
            and inventory_specification.get("sha256") == delivery_binding["source_identity"]["sha256"]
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
        valid_containment_viewports = (
            isinstance(containment, dict)
            and containment.get("status") == "pass"
            and isinstance(containment.get("viewports"), list)
            and len(containment["viewports"]) == len(EXPECTED_CONTAINMENT_VIEWPORTS)
            and all(
                isinstance(item, dict)
                and type(item.get("width")) is int
                and type(item.get("height")) is int
                and isinstance(item.get("theme"), str)
                and item.get("ok") is True
                and item.get("overflowX") is False
                and item.get("overflowY") is False
                for item in containment["viewports"]
            )
            and {
                (item["width"], item["height"], item["theme"])
                for item in containment["viewports"]
            }
            == EXPECTED_CONTAINMENT_VIEWPORTS
        )
        valid_screenshots = (
            isinstance(screenshots, list)
            and len(screenshots) == len(EXPECTED_SCREENSHOT_CAPTURES)
            and all(
                isinstance(item, dict)
                and isinstance(item.get("file"), str)
                and bool(item.get("file"))
                and Path(item["file"]).suffix == ".png"
                and type(item.get("width")) is int
                and type(item.get("height")) is int
                and isinstance(item.get("theme"), str)
                and type(item.get("bytes")) is int
                and item.get("bytes") > 0
                and isinstance(item.get("sha256"), str)
                and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is not None
                and item.get("ok") is True
                and item.get("overflowX") is False
                and item.get("overflowY") is False
                for item in screenshots
            )
            and {
                (item["width"], item["height"], item["theme"])
                for item in screenshots
            }
            == EXPECTED_SCREENSHOT_CAPTURES
        )
        valid_sidecars = (
            isinstance(sidecars, dict)
            and set(sidecars) == {"receipt", "contactSheet"}
            and isinstance(sidecars.get("receipt"), str)
            and bool(sidecars.get("receipt"))
            and isinstance(sidecars.get("contactSheet"), str)
            and bool(sidecars.get("contactSheet"))
            and isinstance(contact_sheet, str)
            and contact_sheet == sidecars.get("contactSheet")
        )
        valid_objective = (
            isinstance(objective, dict)
            and objective.get("status") == "pass"
            and isinstance(objective_checks, list)
            and len(objective_checks) == len(REQUIRED_OBJECTIVE_CHECKS)
            and objective_ids == REQUIRED_OBJECTIVE_CHECKS
            and isinstance(diagnostics, list)
            and diagnostics == []
            and receipt.get("diagnosticCount") == 0
            and receipt.get("diagnosticsTruncated") is False
            and valid_artifact_binding
        )
        valid_contact_evidence = (
            isinstance(contact_evidence, dict)
            and contact_evidence.get("file") == contact_sheet
            and type(contact_evidence.get("bytes")) is int
            and contact_evidence.get("bytes") > 0
            and isinstance(contact_evidence.get("sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", contact_evidence["sha256"]) is not None
        )
        valid_success = (
            receipt.get("status") == "pass"
            and receipt.get("visualReview") == "pending"
            and isinstance(artifact, dict)
            and Path(str(artifact.get("path"))).resolve() == output
            and artifact.get("sha256") == artifact_identity["sha256"]
            and artifact.get("bytes") == artifact_identity["bytes"]
            and valid_containment_viewports
            and isinstance(captures, dict)
            and captures.get("status") == "pass"
            and valid_screenshots
            and valid_sidecars
            and valid_objective
            and valid_contact_evidence
        )
        if not valid_success:
            phase["status"] = "fail"
            phase["receipt_error"] = (
                "visual-check success receipt did not satisfy containment, objective, capture, or identity contract"
            )
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        artifacts = [{"role": "diagram_html", "media_type": "text/html", **artifact_identity}]
        sidecar_payloads: dict[Path, bytes] = {}
        sidecar_values: list[tuple[str, str]] = []
        if isinstance(sidecars, dict):
            for role, value in sidecars.items():
                if isinstance(value, str) and value:
                    sidecar_values.append((f"visual_{role}", value))
        if isinstance(screenshots, list):
            for index, item in enumerate(screenshots):
                if isinstance(item, str):
                    sidecar_values.append((f"visual_screenshot_{index}", item))
                elif isinstance(item, dict):
                    screenshot_path = item.get("file") if isinstance(item.get("file"), str) else item.get("path")
                    if isinstance(screenshot_path, str):
                        sidecar_values.append((f"visual_screenshot_{index}", screenshot_path))
        if isinstance(contact_sheet, str) and contact_sheet:
            sidecar_values.append(("visual_contact_sheet", contact_sheet))
        seen: set[Path] = {output}
        for role, value in sidecar_values:
            raw_candidate = Path(value)
            if not raw_candidate.is_absolute():
                raw_candidate = output.parent / raw_candidate
            try:
                declared_sidecar = raw_candidate.lstat()
                if not stat.S_ISREG(declared_sidecar.st_mode):
                    raise OSError("declared sidecar is not a regular file")
                if raw_candidate.parent.resolve() != output.parent:
                    raise OSError("declared sidecar parent escapes the artifact directory")
                if role == "visual_receipt" and raw_candidate.suffix == ".json":
                    candidate_identity, candidate_payload, _ = _read_stable_regular_file(
                        raw_candidate,
                        maximum_bytes=self.config.max_capture_bytes + 1024,
                    )
                elif role.startswith("visual_screenshot_") and raw_candidate.suffix == ".png":
                    candidate_identity, png_payload, _ = _read_stable_regular_file(
                        raw_candidate,
                        maximum_bytes=MAX_EXPORT_PNG_BYTES,
                    )
                    _validate_png(png_payload)
                    del png_payload
                    candidate_payload = None
                elif role in {"visual_contactSheet", "visual_contact_sheet"} and raw_candidate.suffix == ".html":
                    candidate_identity, _, _ = _read_stable_regular_file(
                        raw_candidate,
                        maximum_bytes=MAX_VISUAL_CONTACT_SHEET_BYTES,
                    )
                    candidate_payload = None
                else:
                    raise ValueError("visual-check sidecar role has an invalid file extension")
                candidate = Path(candidate_identity["path"])
            except (OSError, ValueError) as exc:
                phase["status"] = "fail"
                phase["receipt_error"] = f"visual-check sidecar is missing, unsafe, or unstable: {exc}"
                return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
            if candidate in seen:
                continue
            if candidate.parent != output.parent:
                phase["status"] = "fail"
                phase["receipt_error"] = "visual-check sidecar is missing or escapes the delivered artifact directory"
                return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
            seen.add(candidate)
            if candidate_payload is not None:
                sidecar_payloads[candidate] = candidate_payload
            media_type = "application/json" if candidate.suffix.casefold() == ".json" else "text/html" if candidate.suffix.casefold() == ".html" else "image/png"
            artifacts.append({"role": role, "media_type": media_type, **candidate_identity})
        roles = {str(item.get("role")) for item in artifacts}
        required_roles = {"visual_receipt", "visual_contactSheet"} | {
            f"visual_screenshot_{index}" for index in range(len(screenshots or []))
        }
        if not required_roles <= roles:
            phase["status"] = "fail"
            phase["receipt_error"] = "visual-check receipt did not bind every required sidecar and screenshot"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        artifact_by_path = {Path(str(item["path"])).resolve(): item for item in artifacts}
        identity_claims: list[tuple[Mapping[str, Any], Path]] = []
        for item in screenshots or []:
            if not isinstance(item, dict):
                continue
            candidate = Path(str(item.get("file")))
            if not candidate.is_absolute():
                candidate = output.parent / candidate
            identity_claims.append((item, candidate.resolve()))
        if isinstance(contact_evidence, dict):
            candidate = Path(str(contact_evidence.get("file")))
            if not candidate.is_absolute():
                candidate = output.parent / candidate
            identity_claims.append((contact_evidence, candidate.resolve()))
        for claim, candidate in identity_claims:
            actual = artifact_by_path.get(candidate)
            if not (
                isinstance(actual, dict)
                and actual.get("bytes") == claim.get("bytes")
                and actual.get("sha256") == claim.get("sha256")
            ):
                phase["status"] = "fail"
                phase["receipt_error"] = "visual-check capture identity does not match current sidecar bytes"
                return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        receipt_artifact = next(item for item in artifacts if item.get("role") == "visual_receipt")
        try:
            if int(receipt_artifact["bytes"]) > self.config.max_capture_bytes + 1024:
                raise ValueError("receipt sidecar exceeds the bounded JSON evidence limit")
            sidecar_receipt = _strict_json_loads(
                sidecar_payloads[Path(str(receipt_artifact["path"]))].decode("utf-8")
            )
        except (OSError, UnicodeError, ValueError) as exc:
            phase["status"] = "fail"
            phase["receipt_error"] = f"visual-check receipt sidecar could not be verified: {exc}"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        if sidecar_receipt != receipt or receipt_artifact.get("sha256") != observation.stdout_sha256:
            phase["status"] = "fail"
            phase["receipt_error"] = "visual-check stdout and adjacent receipt sidecar do not match"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        return {
            "status": "SUCCESS",
            "phase": phase,
            "artifacts": artifacts,
            "diagnostics": [],
            "visual_review_status": "pending",
        }

    def compare(
        self,
        base_path: str | Path,
        head_path: str | Path,
        output_path: str | Path,
        *,
        quality: str = "showcase",
        repo_root: str | Path | None = None,
    ) -> dict[str, Any]:
        base = Path(base_path).resolve()
        head = Path(head_path).resolve()
        output = Path(output_path).resolve()
        receipt_path = output.with_suffix(".receipt.json") if output.suffix else Path(f"{output}.receipt.json")
        if any(_paths_alias(candidate, source) for candidate in (output, receipt_path) for source in (base, head)):
            return {"status": "INVOCATION_FAILED", "reason": "comparison outputs must not alias either input"}
        if _paths_alias(output, receipt_path):
            return {"status": "INVOCATION_FAILED", "reason": "comparison HTML and receipt outputs must be distinct"}
        try:
            base_identity = _read_identity(base)
            head_identity = _read_identity(head)
        except OSError as exc:
            return {"status": "INVOCATION_FAILED", "reason": f"comparison input could not be read: {exc}"}
        argv = [
            *self._base_argv("compare"),
            "architecture",
            str(base),
            str(head),
            str(output),
            "--quality",
            quality,
            "--json",
        ]
        if repo_root is not None:
            argv.extend(["--repo-root", str(Path(repo_root).resolve())])
        observation = self.run_process(argv)
        receipt, error = self._receipt(observation, expected_command="compare", expected_type="architecture")
        phase = self._phase_result("compare", observation, receipt, error)
        try:
            inputs_unchanged = _identity_matches(base_identity, base) and _identity_matches(head_identity, head)
        except OSError:
            inputs_unchanged = False
        if not inputs_unchanged:
            phase["status"] = "fail"
            phase["receipt_error"] = "Archify mutated a comparison input"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        if error:
            return {"status": "INVOCATION_FAILED", "reason": error, "phase": phase}
        if receipt and receipt.get("ok") is False:
            return {"status": "COMPARISON_FAILED", "reason": str(receipt.get("error") or "comparison failed"), "phase": phase}
        try:
            artifact_identity = _read_identity(output)
            if receipt_path.resolve().parent != output.parent:
                raise OSError("comparison receipt path escapes the artifact directory")
            receipt_identity = _read_identity(receipt_path)
            if receipt_identity["bytes"] > self.config.max_capture_bytes + 1024:
                raise ValueError("comparison receipt sidecar exceeds the bounded JSON evidence limit")
            sidecar_receipt = _strict_json_loads(receipt_path.read_text(encoding="utf-8"))
        except OSError as exc:
            phase["status"] = "fail"
            phase["receipt_error"] = f"comparison artifact or sidecar identity could not be recomputed: {exc}"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        except (UnicodeError, ValueError) as exc:
            phase["status"] = "fail"
            phase["receipt_error"] = f"comparison sidecar is not valid JSON: {exc}"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        artifact = receipt.get("artifact") if receipt else None
        base_receipt = receipt.get("base") if receipt else None
        head_receipt = receipt.get("head") if receipt else None
        validation = receipt.get("validation") if receipt else None
        valid_success = (
            isinstance(artifact, dict)
            and artifact.get("sha256") == artifact_identity["sha256"]
            and artifact.get("bytes") == artifact_identity["bytes"]
            and receipt.get("completeness") == "complete"
            and isinstance(receipt.get("proofLevel"), str)
            and bool(receipt.get("proofLevel"))
            and isinstance(base_receipt, dict)
            and base_receipt.get("rawSha256") == base_identity["sha256"]
            and base_receipt.get("bytes") == base_identity["bytes"]
            and isinstance(head_receipt, dict)
            and head_receipt.get("rawSha256") == head_identity["sha256"]
            and head_receipt.get("bytes") == head_identity["bytes"]
            and isinstance(validation, dict)
            and isinstance(validation.get("checksPassed"), int)
            and isinstance(validation.get("checkCount"), int)
            and validation.get("checkCount") > 0
            and validation.get("checksPassed") == validation.get("checkCount")
            and validation.get("baseComposition") == "pass"
            and validation.get("headComposition") == "pass"
            and sidecar_receipt == receipt
            and receipt_identity["sha256"] == observation.stdout_sha256
        )
        if not valid_success:
            phase["status"] = "fail"
            phase["receipt_error"] = (
                "comparison receipt completeness, source identity, validation, artifact identity, "
                "or adjacent sidecar did not match"
            )
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        return {
            "status": "SUCCESS",
            "phase": phase,
            "artifacts": [
                {"role": "architecture_delta_html", "media_type": "text/html", **artifact_identity},
                {
                    "role": "architecture_delta_receipt",
                    "media_type": "application/json",
                    **receipt_identity,
                },
            ],
            "diagnostics": [],
        }
