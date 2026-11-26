#!/usr/bin/env python3
"""Capture and compare bounded host state around a Provider installation.

The probe is deliberately independent from the Provider Manager receipt.  It
does not inspect configuration contents beyond a digest and never writes
outside the explicitly supplied report path.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.metadata
import json
import os
import shutil
import site
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

SCHEMA_VERSION = "wuyong-provider-side-effect-snapshot/v1"
MAX_HASH_BYTES = 64 * 1024 * 1024
MAX_COMMAND_BYTES = 2 * 1024 * 1024
MAX_GIT_HOOK_FILES = 256
MAX_GIT_HOOK_BYTES = 64 * 1024 * 1024
PROVIDER_PROCESS_TERMS = (
    "graphify",
    "code-review-graph",
    "codegraph",
    "archify",
    "xerj",
    "moli",
    "cli-anything",
)
HOME_CONFIGURATION_PATHS = (
    ".profile",
    ".bash_profile",
    ".bashrc",
    ".zprofile",
    ".zshrc",
    ".config/fish/config.fish",
    ".codex/config.toml",
    ".codex/mcp.json",
    ".codex/settings.json",
    ".claude.json",
    ".claude/mcp.json",
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".gemini/settings.json",
    ".gemini/mcp_config.json",
    ".gemini/config/mcp_config.json",
    ".cursor/mcp.json",
    ".cursor/settings.json",
    ".config/Code/User/settings.json",
    ".config/Cursor/User/settings.json",
)
ROAMING_CONFIGURATION_PATHS = (
    "Claude/claude_desktop_config.json",
    "Claude/settings.json",
    "Cursor/User/settings.json",
    "Code/User/settings.json",
)
LOCAL_CONFIGURATION_PATHS = (
    "Claude/claude_desktop_config.json",
    "Claude/settings.json",
    "Cursor/User/settings.json",
    "Code/User/settings.json",
)


class ProbeError(RuntimeError):
    """The independent snapshot could not be captured safely."""


def _is_indirect(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction) and is_junction():
        return True
    try:
        attributes = int(getattr(path.lstat(), "st_file_attributes", 0))
    except OSError:
        return False
    reparse = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    return bool(reparse and attributes & reparse)


def _bounded_digest(path: Path) -> dict[str, Any]:
    if not os.path.lexists(path):
        return {"status": "missing"}
    if _is_indirect(path):
        return {"status": "indirect"}
    if not path.is_file():
        return {"status": "wrong-type"}
    size = path.stat().st_size
    if size < 0 or size > MAX_HASH_BYTES:
        return {"status": "oversized", "bytes": size}
    digest = hashlib.sha256()
    observed = 0
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            observed += len(chunk)
            if observed > size:
                raise ProbeError(f"file grew during side-effect snapshot: {path}")
            digest.update(chunk)
    if observed != size or path.stat().st_size != size:
        raise ProbeError(f"file changed during side-effect snapshot: {path}")
    return {"status": "file", "bytes": size, "sha256": digest.hexdigest()}


def _configuration_roots(home: Path) -> dict[str, Path]:
    return {
        "home": home,
        "appdata": Path(os.path.abspath(os.environ.get("APPDATA") or home / "AppData" / "Roaming")),
        "localappdata": Path(
            os.path.abspath(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        ),
    }


def _configuration_state(home: Path) -> dict[str, dict[str, Any]]:
    roots = _configuration_roots(home)
    paths = {
        **{f"home:{relative}": roots["home"] / relative for relative in HOME_CONFIGURATION_PATHS},
        **{
            f"appdata:{relative}": roots["appdata"] / relative
            for relative in ROAMING_CONFIGURATION_PATHS
        },
        **{
            f"localappdata:{relative}": roots["localappdata"] / relative
            for relative in LOCAL_CONFIGURATION_PATHS
        },
    }
    return {name: _bounded_digest(path) for name, path in paths.items()}


def _git_hook_state(repository: Path) -> dict[str, dict[str, Any]]:
    return _hook_directory_state(repository / ".git" / "hooks")


def _hook_directory_state(hooks: Path) -> dict[str, dict[str, Any]]:
    if not hooks.is_dir() or _is_indirect(hooks):
        return {}
    result: dict[str, dict[str, Any]] = {}
    total_bytes = 0
    for path in sorted(hooks.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(hooks).as_posix()
        if path.is_dir() and not _is_indirect(path):
            continue
        if len(result) >= MAX_GIT_HOOK_FILES:
            raise ProbeError("Git Hook snapshot exceeds its file-count bound")
        item = _bounded_digest(path)
        total_bytes += int(item.get("bytes") or 0)
        if total_bytes > MAX_GIT_HOOK_BYTES:
            raise ProbeError("Git Hook snapshot exceeds its aggregate byte bound")
        result[relative] = item
    return result


def _effective_git_hook_state(repository: Path) -> dict[str, Any]:
    git = shutil.which("git")
    if not git:
        return {"status": "unavailable"}
    try:
        configured = _bounded_command([git, "-C", str(repository), "config", "--get", "core.hooksPath"])
        resolved = _bounded_command(
            [git, "-C", str(repository), "rev-parse", "--path-format=absolute", "--git-path", "hooks"]
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "unavailable", "error_type": type(exc).__name__}
    if configured.returncode not in {0, 1} or resolved.returncode != 0:
        return {
            "status": "unavailable",
            "config_exit_code": configured.returncode,
            "resolve_exit_code": resolved.returncode,
        }
    raw_path = resolved.stdout.decode("utf-8", "strict").rstrip("\r\n")
    hooks = Path(raw_path)
    if not raw_path or "\n" in raw_path or "\r" in raw_path or not hooks.is_absolute():
        return {"status": "unavailable", "reason": "git returned a non-absolute or ambiguous hook path"}
    state: dict[str, Any] = {
        "status": "available",
        "path": str(hooks),
        "core_hooks_path": {
            "status": "configured" if configured.returncode == 0 else "unset",
            "sha256": hashlib.sha256(configured.stdout).hexdigest(),
        },
    }
    try:
        state["directory_status"] = (
            "missing" if not os.path.lexists(hooks)
            else "indirect" if _is_indirect(hooks)
            else "directory" if hooks.is_dir()
            else "wrong-type"
        )
        state["files"] = _hook_directory_state(hooks)
    except OSError as exc:
        state.update(status="unavailable", error_type=type(exc).__name__)
    return state


def _powershell_profile_state() -> dict[str, Any]:
    if os.name != "nt":
        return {"status": "not-applicable"}
    profile_names = (
        "AllUsersAllHosts", "AllUsersCurrentHost", "CurrentUserAllHosts", "CurrentUserCurrentHost"
    )
    command = (
        "[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false);"
        "[ordered]@{" + ";".join(name + "=[string]$PROFILE." + name for name in profile_names)
        + "} | ConvertTo-Json -Compress"
    )
    result: dict[str, Any] = {}
    for name in ("powershell", "pwsh"):
        executable = shutil.which(name + ".exe") or shutil.which(name)
        if not executable:
            result[name] = {"status": "unavailable"}
            continue
        try:
            observed = _bounded_command(
                [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            result[name] = {"status": "unavailable", "error_type": type(exc).__name__}
            continue
        shell: dict[str, Any] = {"executable": str(Path(executable).resolve(strict=True))}
        result[name] = shell
        if observed.returncode != 0:
            shell.update(status="unavailable", exit_code=observed.returncode)
            continue
        try:
            profiles = json.loads(observed.stdout.decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError):
            shell.update(status="unavailable", reason="invalid profile path response")
            continue
        if not isinstance(profiles, dict) or set(profiles) != set(profile_names):
            shell.update(status="unavailable", reason="incomplete profile path response")
            continue
        shell.update(status="available", profiles={})
        for profile_name in profile_names:
            raw_path = profiles[profile_name]
            if not isinstance(raw_path, str) or not raw_path or not Path(raw_path).is_absolute():
                shell["profiles"][profile_name] = {"status": "unavailable", "reason": "invalid profile path"}
                continue
            path = Path(raw_path)
            try:
                item = _bounded_digest(path)
            except OSError as exc:
                item = {"status": "unavailable", "error_type": type(exc).__name__}
            shell["profiles"][profile_name] = {"path": str(path), **item}
    return result


def _python_packages() -> list[dict[str, str]]:
    packages = {
        (
            str(distribution.metadata.get("Name") or "").casefold(),
            str(distribution.version),
        )
        for distribution in importlib.metadata.distributions()
    }
    return [
        {"name": name, "version": version}
        for name, version in sorted(packages)
        if name
    ]


def _bounded_command(argv: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess[bytes]:
    completed = subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=False,
        shell=False,
    )
    if len(completed.stdout) > MAX_COMMAND_BYTES or len(completed.stderr) > MAX_COMMAND_BYTES:
        raise ProbeError(f"side-effect probe command exceeded its output bound: {argv[0]}")
    return completed


def _npm_state() -> dict[str, Any]:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
    if not npm:
        return {"status": "unavailable", "root": "", "packages": []}
    root_result = _bounded_command([npm, "root", "--global"])
    list_result = _bounded_command([npm, "list", "--global", "--depth=0", "--json"])
    root = root_result.stdout.decode("utf-8", "replace").strip()
    try:
        payload = json.loads(list_result.stdout.decode("utf-8", "replace") or "{}")
    except json.JSONDecodeError as exc:
        raise ProbeError("npm global package state was not valid JSON") from exc
    dependencies = payload.get("dependencies") or {}
    packages = [
        {"name": str(name), "version": str((value or {}).get("version") or "")}
        for name, value in sorted(dependencies.items())
    ]
    return {
        "status": "available" if root_result.returncode == 0 and list_result.returncode in {0, 1} else "error",
        "executable": str(Path(npm).resolve(strict=True)),
        "root": root,
        "packages": packages,
    }


def _persistent_path_state() -> dict[str, Any]:
    if os.name != "nt":
        return {"kind": "profile-hashes"}
    import winreg

    locations = (
        ("current-user", winreg.HKEY_CURRENT_USER, r"Environment"),
        (
            "local-machine",
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
        ),
    )
    result: dict[str, Any] = {"kind": "windows-registry"}
    for name, hive, key_name in locations:
        try:
            with winreg.OpenKey(hive, key_name, 0, winreg.KEY_READ) as key:
                value, value_type = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            result[name] = {"status": "missing"}
        except OSError as exc:
            result[name] = {"status": "unavailable", "error_type": type(exc).__name__}
        else:
            encoded = str(value).encode("utf-8", "surrogatepass")
            result[name] = {
                "status": "present",
                "sha256": hashlib.sha256(encoded).hexdigest(),
                "value_type": int(value_type),
            }
    return result


def _provider_processes_windows() -> list[dict[str, Any]]:
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell:
        return []
    pattern = "|".join(PROVIDER_PROCESS_TERMS)
    command = (
        "$pattern='" + pattern + "';"
        "Get-CimInstance Win32_Process | Where-Object {"
        "$_.ProcessId -ne $PID -and $_.CommandLine -match $pattern"
        "} | Select-Object ProcessId,Name | ConvertTo-Json -Compress"
    )
    # Keep the query's own Provider terms out of its process command line so
    # concurrent probes cannot report one another as Provider processes.
    encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
    completed = _bounded_command(
        [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    )
    if completed.returncode != 0:
        raise ProbeError("Windows process snapshot failed")
    raw = completed.stdout.decode("utf-8-sig", "replace").strip()
    if not raw:
        return []
    payload = json.loads(raw)
    rows = payload if isinstance(payload, list) else [payload]
    return sorted(
        (
            {"pid": int(row["ProcessId"]), "name": str(row.get("Name") or "")}
            for row in rows
            if int(row.get("ProcessId") or 0) not in {os.getpid(), os.getppid()}
        ),
        key=lambda row: (row["name"].casefold(), row["pid"]),
    )


def _provider_processes_posix() -> list[dict[str, Any]]:
    ps = shutil.which("ps")
    if not ps:
        return []
    completed = _bounded_command([ps, "-eo", "pid=,comm=,args="])
    if completed.returncode != 0:
        raise ProbeError("POSIX process snapshot failed")
    rows: list[dict[str, Any]] = []
    for line in completed.stdout.decode("utf-8", "replace").splitlines():
        parts = line.strip().split(maxsplit=2)
        if len(parts) < 2:
            continue
        pid_text, name = parts[:2]
        command = parts[2] if len(parts) == 3 else name
        folded = command.casefold()
        if not any(term in folded for term in PROVIDER_PROCESS_TERMS):
            continue
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        if pid not in {os.getpid(), os.getppid()}:
            rows.append({"pid": pid, "name": name})
    return sorted(rows, key=lambda row: (row["name"].casefold(), row["pid"]))


def capture(repository: Path, home: Path) -> dict[str, Any]:
    repository = repository.resolve(strict=True)
    home = home.resolve(strict=True)
    return {
        "schema_version": SCHEMA_VERSION,
        "repository": str(repository),
        "home": str(home),
        "process_path_sha256": hashlib.sha256(
            os.environ.get("PATH", "").encode("utf-8", "surrogatepass")
        ).hexdigest(),
        "persistent_path": _persistent_path_state(),
        "python": {
            "executable": str(Path(sys.executable).resolve(strict=True)),
            "base_prefix": str(Path(sys.base_prefix).resolve(strict=True)),
            "user_base": str(site.getuserbase()),
            "user_site": str(site.getusersitepackages()),
            "packages": _python_packages(),
        },
        "npm": _npm_state(),
        "configuration_roots": {
            name: str(path) for name, path in _configuration_roots(home).items()
        },
        "configuration_files": _configuration_state(home),
        "git_hooks": _git_hook_state(repository),
        "effective_git_hooks": _effective_git_hook_state(repository),
        "powershell_profiles": _powershell_profile_state(),
        "provider_named_processes": (
            _provider_processes_windows() if os.name == "nt" else _provider_processes_posix()
        ),
    }


def _write_report(path: Path, payload: dict[str, Any]) -> None:
    path = Path(os.path.abspath(path))
    parent = path.parent
    if _is_indirect(parent) or not parent.is_dir():
        raise ProbeError(f"report parent is unavailable or indirect: {parent}")
    if os.path.lexists(path):
        raise ProbeError(f"side-effect report already exists: {path}")
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if len(encoded) > 8 * 1024 * 1024:
        raise ProbeError("side-effect report exceeds its byte bound")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | int(getattr(os, "O_BINARY", 0))
    descriptor = os.open(path, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb", closefd=True) as handle:
            descriptor = -1
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def compare(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    if baseline.get("schema_version") != SCHEMA_VERSION:
        raise ProbeError("side-effect baseline schema is unsupported")
    changed = {
        key: {"before": baseline.get(key), "after": current.get(key)}
        for key in sorted(set(baseline) | set(current))
        if baseline.get(key) != current.get(key)
    }
    return {
        "schema_version": "wuyong-provider-side-effect-comparison/v1",
        "status": "pass" if not changed else "fail",
        "global_side_effects": sorted(changed),
        "changed": changed,
    }


def selftest() -> int:
    base = {"schema_version": SCHEMA_VERSION, "value": {"a": 1}}
    same = compare(base, dict(base))
    changed = compare(base, {"schema_version": SCHEMA_VERSION, "value": {"a": 2}})
    if same != {
        "schema_version": "wuyong-provider-side-effect-comparison/v1",
        "status": "pass",
        "global_side_effects": [],
        "changed": {},
    }:
        raise ProbeError("same-state comparison failed")
    if changed.get("status") != "fail" or changed.get("global_side_effects") != ["value"]:
        raise ProbeError("changed-state comparison failed")
    with tempfile.TemporaryDirectory(prefix="wuyong-side-effect-probe-") as raw:
        root = Path(raw)
        home = root / "home"
        roaming = root / "roaming"
        local = root / "local"
        (roaming / "Claude").mkdir(parents=True)
        (local / "Cursor" / "User").mkdir(parents=True)
        home.mkdir()
        secret_marker = "must-not-appear-in-the-snapshot"
        (roaming / "Claude" / "settings.json").write_text(secret_marker, encoding="utf-8")
        (local / "Cursor" / "User" / "settings.json").write_text(secret_marker, encoding="utf-8")
        with mock.patch.dict(
            os.environ,
            {"APPDATA": str(roaming), "LOCALAPPDATA": str(local)},
        ):
            roots = _configuration_roots(home)
            configuration = _configuration_state(home)
        if roots != {"home": home, "appdata": roaming, "localappdata": local}:
            raise ProbeError("Windows configuration roots did not honor the explicit environment")
        if (
            configuration["appdata:Claude/settings.json"].get("status") != "file"
            or configuration["localappdata:Cursor/User/settings.json"].get("status") != "file"
        ):
            raise ProbeError("configured roaming/local files were not captured")
        if secret_marker in json.dumps(configuration, ensure_ascii=False):
            raise ProbeError("configuration contents leaked into the side-effect snapshot")
        hook_root = root / "effective-hooks"
        hook_root.mkdir()
        hook = hook_root / "pre-commit"
        hook.write_text(secret_marker, encoding="utf-8")
        git_results = (
            subprocess.CompletedProcess([], 0, str(hook_root).encode(), b""),
            subprocess.CompletedProcess([], 0, (str(hook_root) + "\n").encode(), b""),
        )
        with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch(
            __name__ + "._bounded_command", side_effect=git_results
        ) as git_command:
            first_hooks = _effective_git_hook_state(root)
        if (
            first_hooks.get("status") != "available"
            or first_hooks["path"] != str(hook_root)
            or first_hooks["files"]["pre-commit"].get("status") != "file"
            or git_command.call_args_list[1].args[0][-3:] != ["--path-format=absolute", "--git-path", "hooks"]
        ):
            raise ProbeError("effective Git Hook path was not observed")
        hook.write_text(secret_marker + "-changed", encoding="utf-8")
        with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch(
            __name__ + "._bounded_command", side_effect=git_results
        ):
            second_hooks = _effective_git_hook_state(root)
        delta = compare(
            {"schema_version": SCHEMA_VERSION, "effective_git_hooks": first_hooks},
            {"schema_version": SCHEMA_VERSION, "effective_git_hooks": second_hooks},
        )
        if delta["global_side_effects"] != ["effective_git_hooks"]:
            raise ProbeError("effective Git Hook mutation was not detected")
        if secret_marker in json.dumps(first_hooks):
            raise ProbeError("Git Hook contents leaked into the snapshot")
        if os.name == "nt":
            profile_file = root / "profile.ps1"
            profile_file.write_text(secret_marker, encoding="utf-8")
            paths = {name: str(profile_file) for name in (
                "AllUsersAllHosts", "AllUsersCurrentHost", "CurrentUserAllHosts", "CurrentUserCurrentHost"
            )}
            response = subprocess.CompletedProcess([], 0, json.dumps(paths).encode(), b"")
            with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch(
                __name__ + "._bounded_command", return_value=response
            ) as profile_command:
                before_profiles = _powershell_profile_state()
            if not all(
                "-NoProfile" in call.args[0] and "-NonInteractive" in call.args[0]
                for call in profile_command.call_args_list
            ) or before_profiles["powershell"]["profiles"]["CurrentUserCurrentHost"]["status"] != "file":
                raise ProbeError("PowerShell profile observation did not disable script execution")
            profile_file.write_text(secret_marker + "-changed", encoding="utf-8")
            with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch(
                __name__ + "._bounded_command", return_value=response
            ):
                after_profiles = _powershell_profile_state()
            delta = compare(
                {"schema_version": SCHEMA_VERSION, "powershell_profiles": before_profiles},
                {"schema_version": SCHEMA_VERSION, "powershell_profiles": after_profiles},
            )
            if delta["global_side_effects"] != ["powershell_profiles"]:
                raise ProbeError("PowerShell profile mutation was not detected")
            if secret_marker in json.dumps(before_profiles):
                raise ProbeError("PowerShell profile contents leaked into the snapshot")
            expected_processes = [
                {"pid": os.getpid() + 100001, "name": "powershell.exe"},
                {"pid": os.getpid() + 100002, "name": "python.exe"},
            ]
            process_payload = [
                {"ProcessId": row["pid"], "Name": row["name"]}
                for row in expected_processes
            ] + [{"ProcessId": os.getpid(), "Name": "python.exe"}]
            response = subprocess.CompletedProcess([], 0, json.dumps(process_payload).encode(), b"")
            with mock.patch.object(shutil, "which", return_value=sys.executable), mock.patch(
                __name__ + "._bounded_command", return_value=response
            ) as process_command:
                observed_processes = _provider_processes_windows()
            argv = process_command.call_args.args[0]
            if (
                argv[1:4] != ["-NoProfile", "-NonInteractive", "-EncodedCommand"]
                or any(term in " ".join(argv).casefold() for term in PROVIDER_PROCESS_TERMS)
            ):
                raise ProbeError("Windows process query can match a concurrent probe command line")
            decoded = base64.b64decode(argv[4], validate=True).decode("utf-16-le")
            if (
                not all(term in decoded for term in PROVIDER_PROCESS_TERMS)
                or "Get-CimInstance Win32_Process" not in decoded
                or "$_.ProcessId -ne $PID" not in decoded
                or "$_.CommandLine -match $pattern" not in decoded
                or "Select-Object ProcessId,Name" not in decoded
                or observed_processes != expected_processes
            ):
                raise ProbeError("encoded Windows process query reduced Provider process coverage")
        old_snapshot = {"schema_version": SCHEMA_VERSION}
        if compare(old_snapshot, {**old_snapshot, "effective_git_hooks": first_hooks})["status"] != "fail":
            raise ProbeError("new coverage was silently accepted against an old baseline")
        report = root / "report.json"
        _write_report(report, same)
        if json.loads(report.read_text(encoding="utf-8")) != same:
            raise ProbeError("bounded report round-trip failed")
        try:
            _write_report(report, same)
        except ProbeError:
            pass
        else:
            raise ProbeError("report writer overwrote an existing file")
    print(json.dumps({"status": "PASS", "checks": 16 if os.name == "nt" else 11}, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "compare", "selftest"))
    parser.add_argument("--repository", default=str(Path.cwd()))
    parser.add_argument("--home", default=str(Path.home()))
    parser.add_argument("--output")
    parser.add_argument("--baseline")
    args = parser.parse_args(argv)
    if args.action == "selftest":
        return selftest()
    if not args.output:
        parser.error("capture and compare require --output")
    current = capture(Path(args.repository), Path(args.home))
    if args.action == "capture":
        payload = current
    else:
        if not args.baseline:
            parser.error("compare requires --baseline")
        baseline_path = Path(os.path.abspath(args.baseline))
        if _is_indirect(baseline_path) or not baseline_path.is_file():
            raise ProbeError("side-effect baseline is unavailable or indirect")
        if baseline_path.stat().st_size > 8 * 1024 * 1024:
            raise ProbeError("side-effect baseline exceeds its byte bound")
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        payload = compare(baseline, current)
        payload["baseline_sha256"] = hashlib.sha256(baseline_path.read_bytes()).hexdigest()
        payload["current_snapshot"] = current
    _write_report(Path(args.output), payload)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if payload.get("status", "pass") in {"pass", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
