#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import subprocess
from pathlib import Path


SCRIPT = Path(__file__).with_name("check_versions.py")


def load_module():
    spec = importlib.util.spec_from_file_location("wuyong_skill_maintenance_check_versions", SCRIPT)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    module = load_module()
    assert module.is_safe_upstream("https://example.invalid/repository.git")
    assert module.is_safe_upstream(Path(tempfile.gettempdir()).as_uri())
    for unsafe in (
        "--upload-pack=malicious",
        "ext::sh -c malicious",
        "ssh://example.invalid/repository.git",
        "https://user:secret@example.invalid/repository.git",
        "https://example.invalid/repository.git?token=secret",
    ):
        assert not module.is_safe_upstream(unsafe), unsafe
        assert "secret" not in module.redact_upstream(unsafe).lower()

    assert module.is_safe_branch("main")
    assert not module.is_safe_branch("../main")
    assert not module.is_safe_branch("main.lock")

    sanitized = module.sanitized_git_environment(
        {
            "PATH": os.environ.get("PATH", ""),
            "GIT_DIR": "outside",
            "GIT_CONFIG_COUNT": "1",
            "GIT_SSH_COMMAND": "malicious",
            "SSH_ASKPASS": "malicious",
        }
    )
    assert sanitized["GIT_TERMINAL_PROMPT"] == "0"
    assert sanitized["GCM_INTERACTIVE"] == "Never"
    assert "GIT_DIR" not in sanitized
    assert "GIT_CONFIG_COUNT" not in sanitized
    assert "GIT_SSH_COMMAND" not in sanitized
    assert "SSH_ASKPASS" not in sanitized

    assert module.aggregate_status(
        [{"status": "up_to_date"}, {"status": "diverged"}]
    ) == "diverged"
    assert module.aggregate_status(
        [{"status": "up_to_date"}, {"status": "update_available"}]
    ) == "update_available"

    with tempfile.TemporaryDirectory(prefix="wuyong-skill-maintenance-") as raw:
        missing = Path(raw) / "not-installed"
        target = module.CheckTarget(
            name="fixture",
            local_paths=(str(missing),),
            upstream="https://example.invalid/repository.git",
            upgrade_hint="proposal only",
        )
        result = module.check_target(target, network_enabled=False)
        assert result["status"] == "not_installed"
        assert result["relation"] == "not_installed"
        assert result["upgrade_available"] is False

    root = Path(__file__).resolve().parents[4]
    context_selftest = subprocess.run(
        [sys.executable, str(root / "scripts/run_context_governance_selftest.py")],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert context_selftest.returncode == 0, context_selftest.stdout + context_selftest.stderr

    print(json.dumps({"status": "PASS", "checks": 6}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
