#!/usr/bin/env python3
"""Thin, fail-closed adapter for the public Archify CLI contract.

The adapter deliberately treats Archify Typed IR and provider receipts as opaque
provider-owned data.  It validates only the stable process/receipt boundary that
mouse-skill needs in order to classify an invocation truthfully.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import signal
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence


SUPPORTED_TYPES = frozenset({"architecture", "workflow", "sequence", "dataflow", "lifecycle"})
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
MINIMUM_VERSION = (2, 15, 0)
MAXIMUM_VERSION_EXCLUSIVE = (3, 0, 0)
RECEIPT_SCHEMA_VERSION = 1
DEFAULT_CAPTURE_BYTES = 1_048_576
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


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_identity(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    digest = hashlib.sha256()
    total = 0
    with resolved.open("rb") as handle:
        while True:
            chunk = handle.read(1_048_576)
            if not chunk:
                break
            total += len(chunk)
            digest.update(chunk)
    return {"path": str(resolved), "bytes": total, "sha256": digest.hexdigest()}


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
    stdout_truncated: bool
    stderr_truncated: bool
    timed_out: bool
    launch_error: str | None
    duration_ms: int

    def evidence(self, phase: str) -> dict[str, Any]:
        return {
            "phase": phase,
            "argv": list(self.argv),
            "returncode": self.returncode,
            "timed_out": self.timed_out,
            "launch_error": self.launch_error,
            "duration_ms": self.duration_ms,
            "stdout_sha256": self.stdout_sha256,
            "stderr_sha256": self.stderr_sha256,
            "stdout_truncated": self.stdout_truncated,
            "stderr_truncated": self.stderr_truncated,
            "stderr_summary": self.stderr,
        }


@dataclass(frozen=True)
class ResolvedLauncher:
    argv_prefix: tuple[str, ...]
    source: str
    entry_path: Path | None
    package_root: Path | None
    version: str | None
    version_source: str


class _BoundedStreamCollector:
    """Drain one child stream without retaining more than the evidence limit."""

    def __init__(self, limit: int, limit_event: threading.Event) -> None:
        self.limit = max(0, int(limit))
        self.limit_event = limit_event
        self.captured = bytearray()
        self.digest = hashlib.sha256()
        self.total = 0
        self.error: OSError | None = None

    def drain(self, stream: Any) -> None:
        try:
            while True:
                chunk = stream.read(65_536)
                if not chunk:
                    break
                self.digest.update(chunk)
                self.total += len(chunk)
                remaining = self.limit - len(self.captured)
                if remaining > 0:
                    self.captured.extend(chunk[:remaining])
                if self.total > self.limit:
                    self.limit_event.set()
        except OSError as exc:
            self.error = exc
            self.limit_event.set()
        finally:
            try:
                stream.close()
            except OSError:
                pass

    @property
    def truncated(self) -> bool:
        return self.total > self.limit

    @property
    def sha256(self) -> str:
        return self.digest.hexdigest()

    def text(self) -> str:
        return bytes(self.captured).decode("utf-8", errors="replace")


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
            payload = json.loads(package_path.read_text(encoding="utf-8"))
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

    def _terminate_process_tree(self, process: subprocess.Popen[bytes], env: Mapping[str, str]) -> None:
        """Best-effort termination of the complete task-owned process tree."""

        if process.poll() is not None:
            return
        if os.name == "nt":
            taskkill = self._which("taskkill.exe", env) or self._which("taskkill", env)
            if taskkill:
                try:
                    subprocess.run(
                        [taskkill, "/PID", str(process.pid), "/T", "/F"],
                        cwd=self.config.cwd,
                        env=dict(env),
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        shell=False,
                        timeout=5,
                        check=False,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except (OSError, subprocess.TimeoutExpired):
                    pass
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (OSError, ProcessLookupError):
                pass
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        try:
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass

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
                stdout_truncated=False,
                stderr_truncated=False,
                timed_out=False,
                launch_error=message,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        limit_event = threading.Event()
        stdout_collector = _BoundedStreamCollector(capture_limit, limit_event)
        stderr_collector = _BoundedStreamCollector(capture_limit, limit_event)
        process: subprocess.Popen[bytes] | None = None
        timed_out = False
        try:
            process = subprocess.Popen(
                list(argv_values),
                cwd=self.config.cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                start_new_session=os.name != "nt",
                creationflags=(
                    getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
                ),
            )
            assert process.stdout is not None and process.stderr is not None
            stdout_thread = threading.Thread(
                target=stdout_collector.drain,
                args=(process.stdout,),
                name="archify-stdout",
                daemon=True,
            )
            stderr_thread = threading.Thread(
                target=stderr_collector.drain,
                args=(process.stderr,),
                name="archify-stderr",
                daemon=True,
            )
            stdout_thread.start()
            stderr_thread.start()
            deadline = started + max(0.0, float(timeout))
            while process.poll() is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    self._terminate_process_tree(process, env)
                    break
                if limit_event.wait(timeout=min(0.02, remaining)):
                    self._terminate_process_tree(process, env)
                    break
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._terminate_process_tree(process, env)
            stdout_thread.join(timeout=5)
            stderr_thread.join(timeout=5)
            capture_error = stdout_collector.error or stderr_collector.error
            if capture_error is not None:
                launch_error = self._redact_text(f"process output capture failed: {capture_error}")
            elif stdout_thread.is_alive() or stderr_thread.is_alive():
                launch_error = "process output capture did not close after termination"
            else:
                launch_error = None
            return ProcessObservation(
                argv=argv_values,
                returncode=None if timed_out else process.returncode,
                stdout=stdout_collector.text(),
                stderr=self._redact_text(stderr_collector.text()),
                stdout_sha256=stdout_collector.sha256,
                stderr_sha256=stderr_collector.sha256,
                stdout_truncated=stdout_collector.truncated,
                stderr_truncated=stderr_collector.truncated,
                timed_out=timed_out,
                launch_error=launch_error,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        except OSError as exc:
            if process is not None:
                self._terminate_process_tree(process, env)
            message = self._redact_text(str(exc))
            return ProcessObservation(
                argv=argv_values,
                returncode=None,
                stdout="",
                stderr="",
                stdout_sha256=_sha256_bytes(b""),
                stderr_sha256=_sha256_bytes(b""),
                stdout_truncated=False,
                stderr_truncated=False,
                timed_out=False,
                launch_error=message,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        except BaseException:
            if process is not None:
                self._terminate_process_tree(process, env)
            raise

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
            or help_observation.timed_out
            or help_observation.stdout_truncated
            or help_observation.stderr_truncated
            or help_observation.returncode != 0
            or doctor_observation.launch_error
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
        try:
            receipt = json.loads(observation.stdout.strip())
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
        if _paths_alias(source, output):
            return {"status": "INVOCATION_FAILED", "reason": "delivery output must not alias the source"}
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
        except OSError as exc:
            phase["status"] = "fail"
            phase["receipt_error"] = f"delivered artifact identity could not be recomputed: {exc}"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        specification = receipt.get("specification") if receipt else None
        artifact = receipt.get("artifact") if receipt else None
        validation = receipt.get("validation") if receipt else None
        output_matches = receipt and Path(str(receipt.get("output"))).resolve() == output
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
        if not (output_matches and identity_matches and validation_ok):
            phase["status"] = "fail"
            phase["receipt_error"] = "success receipt output, digest, byte count, or validation summary did not match"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        return {
            "status": "SUCCESS",
            "phase": phase,
            "artifacts": [{"role": "diagram_html", "media_type": "text/html", **artifact_identity}],
            "diagnostics": [],
        }

    def visual_check(self, output_path: str | Path) -> dict[str, Any]:
        output = Path(output_path).resolve()
        try:
            artifact_identity = _read_identity(output)
        except OSError as exc:
            return {"status": "INVOCATION_FAILED", "reason": f"visual-check artifact could not be read: {exc}"}
        argv = [*self._base_argv("visual-check"), str(output), "--json"]
        observation = self.run_process(argv)
        receipt, error = self._receipt(observation, expected_command="visual-check", expected_type=None)
        phase = self._phase_result("visual-check", observation, receipt, error)
        try:
            artifact_unchanged = _identity_matches(artifact_identity, output)
        except OSError:
            artifact_unchanged = False
        if not artifact_unchanged:
            phase["status"] = "fail"
            phase["receipt_error"] = "Archify visual-check mutated the delivered artifact"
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
        sidecars = receipt.get("sidecars") if receipt else None
        valid_screenshots = (
            isinstance(screenshots, list)
            and bool(screenshots)
            and len(screenshots) <= 16
            and all(
                isinstance(item, dict)
                and isinstance(item.get("file"), str)
                and bool(item.get("file"))
                and item.get("ok") is True
                and item.get("overflowX") is False
                and item.get("overflowY") is False
                for item in screenshots
            )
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
        valid_success = (
            receipt.get("status") == "pass"
            and receipt.get("visualReview") == "pending"
            and isinstance(artifact, dict)
            and Path(str(artifact.get("path"))).resolve() == output
            and artifact.get("sha256") == artifact_identity["sha256"]
            and artifact.get("bytes") == artifact_identity["bytes"]
            and isinstance(containment, dict)
            and containment.get("status") == "pass"
            and isinstance(captures, dict)
            and captures.get("status") == "pass"
            and valid_screenshots
            and valid_sidecars
        )
        if not valid_success:
            phase["status"] = "fail"
            phase["receipt_error"] = "visual-check success receipt did not satisfy containment/capture/identity contract"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        artifacts = [{"role": "diagram_html", "media_type": "text/html", **artifact_identity}]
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
            candidate = Path(value)
            if not candidate.is_absolute():
                candidate = output.parent / candidate
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            if candidate.parent != output.parent or not candidate.is_file():
                phase["status"] = "fail"
                phase["receipt_error"] = "visual-check sidecar is missing or escapes the delivered artifact directory"
                return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
            seen.add(candidate)
            media_type = "application/json" if candidate.suffix.casefold() == ".json" else "text/html" if candidate.suffix.casefold() == ".html" else "image/png"
            artifacts.append({"role": role, "media_type": media_type, **_read_identity(candidate)})
        roles = {str(item.get("role")) for item in artifacts}
        required_roles = {"visual_receipt", "visual_contactSheet"} | {
            f"visual_screenshot_{index}" for index in range(len(screenshots or []))
        }
        if not required_roles <= roles:
            phase["status"] = "fail"
            phase["receipt_error"] = "visual-check receipt did not bind every required sidecar and screenshot"
            return {"status": "INVOCATION_FAILED", "reason": phase["receipt_error"], "phase": phase}
        receipt_artifact = next(item for item in artifacts if item.get("role") == "visual_receipt")
        try:
            if int(receipt_artifact["bytes"]) > self.config.max_capture_bytes + 1024:
                raise ValueError("receipt sidecar exceeds the bounded JSON evidence limit")
            sidecar_receipt = json.loads(Path(str(receipt_artifact["path"])).read_text(encoding="utf-8"))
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
            sidecar_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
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
