#!/usr/bin/env python3
"""Run the pinned, unmodified Harness2 benchmark CLIs in an experiment workspace."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

from snapshot import SnapshotError, verify

HERE = Path(__file__).resolve().parent
MODULES = {
    "setup": "setup", "check": "check", "run": "run_sweep",
    "judge": "judge", "report": "report", "demo": "demo", "bridge": "bridge",
}
MARKER = ".harness2-workspace.json"
BOOTSTRAP = (
    "import os,runpy,sys;"
    "sys.dont_write_bytecode=True;"
    "sys.path.insert(0,sys.argv.pop(1));"
    "module=sys.argv.pop(1);"
    "sys.argv[0]=module;"
    "runpy.run_module(module,run_name='__main__')"
)


class ToolError(RuntimeError):
    pass


def source_paths(tool_root: str | None = None) -> tuple[Path, Path]:
    explicit = tool_root or os.environ.get("HARNESS2_TOOL_ROOT")
    if explicit:
        root = Path(explicit).expanduser().resolve()
        source, manifest = root / "harness2", root / "harness2.upstream.json"
    elif (HERE / "harness2.upstream.json").is_file():
        source, manifest = HERE / "harness2", HERE / "harness2.upstream.json"
    else:
        # In a repository checkout only; copied Skills do not contain this snapshot.
        source = HERE.parents[2] / "3rd-project" / "harness2"
        manifest = source.with_name("harness2.upstream.json")
    if not manifest.is_file():
        raise ToolError(
            "tool-not-installed: use the repository CLI's install --target-root DIR, "
            "then set HARNESS2_TOOL_ROOT to that directory (ordinary Skill copy installation "
            "does not install Harness2)."
        )
    return source, manifest


def _plain_path(path: Path) -> None:
    for entry in (path, *path.parents):
        if entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction()):
            raise ToolError(f"linked workspace/install paths are unsupported: {entry}")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _runtime_files(source: Path) -> dict[str, Path]:
    files = {}
    for folder, destination in (("harness2", ".harness2-code/harness2"), ("third_party", "third_party")):
        for path in sorted((source / folder).rglob("*")):
            if path.is_file():
                files[f"{destination}/{path.relative_to(source / folder).as_posix()}"] = path
    return files


def prepare_workspace(source: Path, manifest: Path, workspace: Path) -> Path:
    """Use upstream's wheel layout: config resolves .env/dependencies/runs in cwd."""
    workspace = Path(os.path.abspath(workspace.expanduser()))
    _plain_path(workspace)
    source = source.resolve()
    if workspace == source or source in workspace.parents or workspace in source.parents:
        raise ToolError("experiment workspace must be separate from the immutable snapshot")
    expected = _runtime_files(source)
    receipt = {
        "schema": "mouse-skill-harness2-workspace/v1",
        "manifest_sha256": _digest(manifest),
        "files": {relative: _digest(path) for relative, path in expected.items()},
    }
    marker = workspace / MARKER
    if marker.exists():
        _plain_path(marker)
        saved = json.loads(marker.read_text(encoding="utf-8"))
        if saved != receipt:
            raise ToolError("workspace belongs to a different Harness2 revision; use a new workspace")
        actual = set()
        for root in (workspace / ".harness2-code", workspace / "third_party"):
            _plain_path(root)
            for path in root.rglob("*"):
                _plain_path(path)
                if path.is_file():
                    actual.add(path.relative_to(workspace).as_posix())
        if actual != set(expected):
            raise ToolError("managed runtime files were added or removed; use a new workspace")
        for relative, digest in receipt["files"].items():
            if _digest(workspace / relative) != digest:
                raise ToolError(f"managed runtime was modified: {relative}")
        return workspace
    for relative in (".harness2-code", "third_party"):
        if (workspace / relative).exists():
            raise ToolError(f"refusing to overwrite an unowned workspace path: {relative}")
    workspace.mkdir(parents=True, exist_ok=True)
    for relative, path in expected.items():
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    marker.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return workspace


def install(source: Path, manifest: Path, target_root: Path) -> dict:
    target = Path(os.path.abspath(target_root.expanduser()))
    _plain_path(target)
    if target == source.resolve() or source.resolve() in target.parents:
        raise ToolError("installation target must be outside the immutable snapshot")
    if target.exists():
        raise ToolError("installation target already exists; choose a new directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".harness2-install-", dir=target.parent) as temporary:
        staging = Path(temporary) / "tool"
        staging.mkdir()
        shutil.copytree(source, staging / "harness2")
        shutil.copyfile(manifest, staging / "harness2.upstream.json")
        for name in ("harness2_tool.py", "snapshot.py"):
            shutil.copyfile(HERE / name, staging / name)
        verify(staging / "harness2", staging / "harness2.upstream.json")
        (staging / "install-receipt.json").write_text(json.dumps({
            "schema": "mouse-skill-harness2-install/v1",
            "manifest_sha256": _digest(manifest),
            "entrypoint": "harness2_tool.py",
        }, indent=2) + "\n", encoding="utf-8")
        staging.rename(target)
    return {"status": "installed", "tool_root": str(target), "entrypoint": str(target / "harness2_tool.py")}


def experiment_commands(arguments: list[str]) -> list[tuple[str, list[str]]]:
    """Preserve the same benchmark identity across refinement, judging and reporting."""
    if "--dry-run" in arguments or "--help" in arguments or "-h" in arguments:
        return [("run", arguments)]
    identity = []
    flags = {"--bench", "--subset", "--substrate", "--k", "--mode", "--modes", "--seed"}
    value_options = flags | {"--split", "--split-file", "--workers", "--only-domains", "--max-tasks"}
    index = 0
    while index < len(arguments):
        token = arguments[index]
        option = token.split("=", 1)[0]
        if option not in value_options:
            raise ToolError(f"experiment requires full option names; unsupported option: {token}")
        if option in flags:
            identity.append(token)
        if "=" not in token:
            index += 1
            if index == len(arguments):
                raise ToolError(f"missing value for {token}")
            if option in flags:
                identity.append(arguments[index])
        index += 1
    return [("run", arguments), ("judge", identity), ("report", identity)]


def _wsl_path(path: Path, distro: str | None) -> str:
    prefix = ["wsl.exe"] + (["--distribution", distro] if distro else [])
    result = subprocess.run(prefix + ["--exec", "wslpath", "-a", str(path)], capture_output=True)
    if result.returncode:
        raise ToolError("WSL path translation failed; specify an available --wsl-distro")
    return result.stdout.decode("utf-8").strip()


def wsl_command(args, source: Path) -> list[str]:
    if not shutil.which("wsl.exe"):
        raise ToolError("Linux is required; WSL is unavailable")
    distro = args.wsl_distro
    prefix = ["wsl.exe"] + (["--distribution", distro] if distro else [])
    # The same verified launcher handles preparation, execution, and exit codes in Linux.
    command = prefix + ["--exec", args.python or "python3", "-B", "-X", "utf8",
                        _wsl_path(HERE / "harness2_tool.py", distro),
                        "--runtime", "native", "--tool-root", _wsl_path(source.parent, distro),
                        "--workspace", _wsl_path(args.workspace.absolute(), distro)]
    if args.plan:
        command.append("--plan")
    command += [args.action, "--", *args.upstream]
    return command


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool-root", help="directory containing harness2/ and harness2.upstream.json")
    parser.add_argument("--workspace", type=Path, help="experiment directory for .env, dependencies and runs")
    parser.add_argument("--runtime", choices=("auto", "native", "wsl"), default="auto")
    parser.add_argument("--wsl-distro", help="explicit WSL distribution; no default distribution is changed")
    parser.add_argument("--python", help="Python 3.12/3.13 executable (Linux path when using WSL)")
    parser.add_argument("--plan", action="store_true", help="show the launch plan without writes or model calls")
    parser.add_argument("--target-root", type=Path, help="new independent installation directory")
    parser.add_argument("action", choices=("status", "install", "experiment", *MODULES))
    parser.add_argument("upstream", nargs=argparse.REMAINDER, help="original CLI arguments after --")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.upstream = args.upstream[1:] if args.upstream[:1] == ["--"] else args.upstream
    try:
        source, manifest = source_paths(args.tool_root)
        coverage = {}
        metadata = verify(source, manifest, coverage=coverage)
        if args.action == "status":
            print(json.dumps({
                "status": "verified", "source_root": str(source),
                "manifest": str(manifest), "upstream": metadata.get("upstream"),
                "runtime_requirement": "Linux with Python >=3.12,<3.14",
                "native_runtime_supported": sys.platform.startswith("linux") and (3, 12) <= sys.version_info[:2] < (3, 14),
                "commands": ["experiment", *MODULES],
                "model_availability": "unverified",
                "snapshot_verification_coverage": coverage,
            }, ensure_ascii=False, indent=2))
            return 0
        if args.action == "install":
            if args.target_root is None:
                raise ToolError("install requires --target-root before the action")
            if args.plan:
                print(json.dumps({"action": "install", "source": str(source), "target": str(args.target_root)}))
            else:
                print(json.dumps(install(source, manifest, args.target_root), indent=2))
            return 0
        if args.workspace is None:
            raise ToolError("execution requires --workspace before the action")
        use_wsl = args.runtime == "wsl" or (args.runtime == "auto" and sys.platform == "win32")
        if use_wsl:
            return subprocess.call(wsl_command(args, source))
        executable = args.python or sys.executable
        probe = subprocess.run([executable, "-c", "import json,sys;print(json.dumps([sys.platform,list(sys.version_info[:2])]))"],
                               capture_output=True, text=True, check=True)
        platform_name, version = json.loads(probe.stdout)
        if platform_name != "linux" or not (3, 12) <= tuple(version) < (3, 14):
            raise ToolError("Harness2 requires Linux and Python 3.12/3.13; use --runtime wsl --wsl-distro DISTRO on Windows")
        commands = experiment_commands(args.upstream) if args.action == "experiment" else [(args.action, args.upstream)]
        if args.plan:
            print(json.dumps({"status": "planned", "workspace": str(args.workspace.absolute()),
                              "steps": [{"action": action, "arguments": arguments} for action, arguments in commands],
                              "model_calls_started": False}, indent=2))
            return 0
        workspace = prepare_workspace(source, manifest, args.workspace)
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        for action, arguments in commands:
            command = [executable, "-B", "-X", "utf8", "-c", BOOTSTRAP,
                       str(workspace / ".harness2-code"), f"harness2.cli.{MODULES[action]}", *arguments]
            result = subprocess.run(command, cwd=workspace, env=environment)
            if result.returncode:
                return result.returncode
        return 0
    except (ToolError, SnapshotError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "blocked", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
