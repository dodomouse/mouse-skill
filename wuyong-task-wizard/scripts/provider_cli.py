#!/usr/bin/env python3
"""Provider Hub 的内部诊断命令；不安装、不升级 Provider。"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

HUB = Path(__file__).resolve().parents[1] / "internal-runtime" / "provider-hub"


def _load(filename: str, name: str) -> Any:
    if str(HUB) not in sys.path:
        sys.path.insert(0, str(HUB))
    path = HUB / filename
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load Provider Hub component: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@contextmanager
def _doctor_artifact_directory(raw: str | None, workspace: Path, runner: Any) -> Iterator[Path]:
    if raw is None:
        with tempfile.TemporaryDirectory(prefix="wuyong-provider-doctor-") as temporary:
            yield Path(temporary).resolve(strict=True)
        return
    requested = Path(raw)
    if not requested.is_absolute() or ".." in requested.parts:
        raise ValueError("doctor artifact root must be an absolute path without traversal")
    # Reuse the installed runner's path contract from the filesystem anchor so
    # every ancestor is checked before any Provider can create an output.
    artifact_root = runner._assert_direct_path(requested, Path(requested.anchor), kind="directory")
    if artifact_root == workspace or workspace in artifact_root.parents or artifact_root in workspace.parents:
        raise ValueError("doctor artifact root must not overlap the installation root")
    if any(artifact_root.iterdir()):
        raise ValueError("doctor artifact root must be empty; existing files are preserved")
    # This explicit directory belongs to the caller. Keep the runner's bounded
    # files and their original receipt paths for later digest verification.
    yield artifact_root


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-root", default=str(Path(__file__).resolve().parents[2]))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    doctor = sub.add_parser("doctor")
    doctor.add_argument("--artifact-root", help="retain doctor artifacts in an existing empty absolute directory outside the installation root")
    resolve = sub.add_parser("resolve")
    resolve.add_argument("provider_id", choices=("graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli"))
    args = parser.parse_args()
    resolver = _load("provider_resolver.py", "_wuyong_provider_resolver_cli")
    try:
        if args.command == "list":
            runtime = resolver.load_runtime(args.install_root)
            providers = []
            for item in runtime["providers"]:
                resolved_item = resolver.resolve_provider(args.install_root, str(item.get("id") or ""))
                providers.append({"id": resolved_item["id"], "version": resolved_item["active_version"], "health_status": resolved_item["health_status"], "source_revision": resolved_item["provider_source_revision"]})
            result = {"status": "pass", "installation_id": runtime["installation_id"], "providers": providers}
        elif args.command == "resolve":
            result = {"status": "pass", "provider": resolver.resolve_provider(args.install_root, args.provider_id)}
        else:
            runner = _load("provider_runner.py", "_wuyong_provider_runner_cli")
            health = _load("provider_health.py", "_wuyong_provider_health_cli")
            checks = []
            workspace = Path(args.install_root).resolve(strict=True)
            with _doctor_artifact_directory(args.artifact_root, workspace, runner) as artifact_root:
                for provider_id in ("graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli"):
                    try:
                        resolved = resolver.resolve_provider(args.install_root, provider_id)
                        request = {"schema_version": "wuyong-provider-request/v1", "provider_id": provider_id, "capability": "handshake", "workspace_root": str(workspace), "revision": {"base": "", "head": "WORKTREE"}, "scope": {"include": [], "exclude": [], "no_touch": []}, "limits": {"max_files": 1, "max_nodes": 1, "max_output_bytes": 1048576, "timeout_seconds": 30}, "network_policy": "offline", "background_policy": "forbidden", "artifact_root": str(artifact_root)}
                        run = runner.run_provider(request, resolved)
                        record = health.health_record(resolved, run["receipt"])
                        checks.append({"provider_id": provider_id, "status": "pass" if record["status"] == "healthy" else "failed", "resolution": resolved["resolution"], "health": record, "receipt": run["receipt"]})
                    except Exception as exc:
                        checks.append({"provider_id": provider_id, "status": "failed", "detail": str(exc)})
            result = {"status": "pass" if all(item["status"] == "pass" for item in checks) else "failed", "checks": checks}
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if result["status"] == "pass" else 1
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "detail": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
