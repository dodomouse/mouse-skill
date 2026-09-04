#!/usr/bin/env python3
"""显式运行锁定外部 Provider 的真实、短生命周期验收。

只有 ``WUYONG_EXTERNAL_PROVIDER_E2E=1`` 时才运行；普通自测不会联网、不会
安装 Provider，也不会调用任何上游安装、Hook、MCP 或后台进程命令。
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
HUB = ROOT / "wuyong-task-wizard" / "internal-runtime" / "provider-hub"


def _load(filename: str, module_name: str) -> Any:
    if str(HUB) not in sys.path:
        sys.path.insert(0, str(HUB))
    spec = importlib.util.spec_from_file_location(module_name, HUB / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load Provider Hub component: {filename}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _request(provider_id: str, capability: str, workspace: Path, artifacts: Path, **options: str) -> dict[str, Any]:
    return {
        "schema_version": "wuyong-provider-request/v1",
        "provider_id": provider_id,
        "capability": capability,
        "workspace_root": str(workspace.resolve(strict=True)),
        "revision": {"base": "", "head": "WORKTREE"},
        "scope": {"include": [], "exclude": [], "no_touch": []},
        "limits": {
            "max_files": 10000,
            "max_nodes": 50000,
            "max_output_bytes": 16 * 1024 * 1024,
            "timeout_seconds": 300,
        },
        "network_policy": "offline",
        "background_policy": "forbidden",
        "artifact_root": str(artifacts.resolve(strict=True)),
        "provider_options": options,
    }


def _run(runner: Any, resolver: Any, install_root: Path, request: dict[str, Any]) -> dict[str, Any]:
    runtime = resolver.resolve_provider(install_root, request["provider_id"])
    result = runner.run_provider(request, runtime)
    receipt = result["receipt"]
    if receipt.get("status") != "success" or int(receipt.get("exit_code", 1)) != 0:
        raise RuntimeError(f"{request['provider_id']} {request['capability']} failed: {receipt}")
    return result


def _minimal_pdf() -> bytes:
    # A deterministic one-page PDF used only to prove the mixed-input fixture is
    # present.  Graphify's offline E2E deliberately exercises code-only mode.
    return (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
        b"trailer<</Root 1 0 R>>\n%%EOF\n"
    )


def main() -> int:
    if os.environ.get("WUYONG_EXTERNAL_PROVIDER_E2E") != "1":
        print(json.dumps({"status": "SKIP", "reason": "set WUYONG_EXTERNAL_PROVIDER_E2E=1"}))
        return 0
    if len(sys.argv) != 2:
        raise SystemExit("usage: provider_e2e.py <installed-skill-root>")
    install_root = Path(sys.argv[1]).resolve(strict=True)
    resolver = _load("provider_resolver.py", "_wuyong_provider_resolver_e2e")
    runner = _load("provider_runner.py", "_wuyong_provider_runner_e2e")

    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="wuyong-provider-e2e-") as raw:
        temporary = Path(raw)
        project = temporary / "project"
        artifacts = temporary / "artifacts"
        project.mkdir()
        artifacts.mkdir()
        (project / "service.py").write_text(
            "from helper import normalize\n\ndef execute(value):\n    return normalize(value)\n",
            encoding="utf-8",
        )
        (project / "helper.py").write_text(
            "def normalize(value):\n    return value.strip().lower()\n",
            encoding="utf-8",
        )
        (project / "README.md").write_text("# Fixture\n\nThe execute operation normalizes input.\n", encoding="utf-8")
        (project / "manual.pdf").write_bytes(_minimal_pdf())

        graphify = _run(runner, resolver, install_root, _request("graphify", "code-extraction", project, artifacts))
        results.append({"provider": "graphify", "capability": "code-extraction", "receipt": graphify["receipt"]})

        review_workspace = Path(os.environ.get("WUYONG_CRG_E2E_WORKSPACE", str(ROOT))).resolve(strict=True)
        review = _run(runner, resolver, install_root, _request("code-review-graph", "build", review_workspace, artifacts))
        results.append({"provider": "code-review-graph", "capability": "build", "receipt": review["receipt"]})
        delta_request = _request("code-review-graph", "diff-impact", review_workspace, artifacts)
        delta_request["revision"] = {"base": "HEAD~1", "head": "WORKTREE"}
        delta = _run(runner, resolver, install_root, delta_request)
        results.append({"provider": "code-review-graph", "capability": "diff-impact", "receipt": delta["receipt"]})

        codegraph = _run(runner, resolver, install_root, _request("codegraph", "index", project, artifacts))
        results.append({"provider": "codegraph", "capability": "index", "receipt": codegraph["receipt"]})
        state_receipt = project / ".codegraph-wuyong" / "wuyong-provider-state.json"
        if not state_receipt.is_file():
            state_entries = sorted(
                str(item.relative_to(project))
                for item in (project / ".codegraph-wuyong").rglob("*")
            ) if (project / ".codegraph-wuyong").is_dir() else []
            raise RuntimeError(
                "CodeGraph index did not retain its Wuyong state receipt: "
                f"entries={state_entries}, receipt={codegraph['receipt']}"
            )
        query = _request("codegraph", "symbol-search", project, artifacts, query="execute")
        query_result = _run(runner, resolver, install_root, query)
        results.append({"provider": "codegraph", "capability": "symbol-search", "receipt": query_result["receipt"]})

        diagram_source = ROOT / "3rd-project" / "archify" / "archify" / "examples" / "web-app.architecture.json"
        diagram_workspace = temporary / "diagram"
        diagram_workspace.mkdir()
        shutil.copy2(diagram_source, diagram_workspace / "input.json")
        validate = _request(
            "archify", "validate", diagram_workspace, artifacts,
            diagram_type="architecture", input_path="input.json",
        )
        validate_result = _run(runner, resolver, install_root, validate)
        results.append({"provider": "archify", "capability": "validate", "receipt": validate_result["receipt"]})
        deliver = _request(
            "archify", "deliver", diagram_workspace, artifacts,
            diagram_type="architecture", input_path="input.json", output_path="web-app.html",
        )
        deliver_result = _run(runner, resolver, install_root, deliver)
        results.append({"provider": "archify", "capability": "deliver", "receipt": deliver_result["receipt"]})

    print(json.dumps({"status": "PASS", "checks": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
