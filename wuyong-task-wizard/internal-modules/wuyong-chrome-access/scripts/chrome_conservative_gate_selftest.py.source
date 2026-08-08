#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


SCRIPT_DIR = Path(__file__).resolve().parent
MODULE_PATH = SCRIPT_DIR / "chrome_access.py"
SPEC = importlib.util.spec_from_file_location("wuyong_chrome_access_gate_test", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot load chrome_access")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def request(download_root: Path | None = None) -> dict:
    payload = {
        "requested_url": "https://example.com/release.zip",
        "allowed_domains": ["example.com"],
        "allowed_url_prefixes": ["https://example.com/"],
        "allowed_actions": ["download-file", "right-click", "hotkey"],
        "mode": "foreground-assisted",
        "raw_evidence_policy": MODULE.RAW_EVIDENCE_POLICY,
        "allow_download": True,
        "explicit_download_urls": ["https://example.com/release.zip"],
        "download_auto_finalize_timeout_seconds": 0.2,
        "access_id": "conservative-gate-selftest",
    }
    if download_root is not None:
        payload["download_search_roots"] = [str(download_root)]
    return payload


def main() -> int:
    original_adapter = MODULE.current_adapter
    original_execute = MODULE.execute_single_action_windows
    try:
        MODULE.current_adapter = lambda: {"adapter": "windows-ui-automation", "platform": "windows"}
        MODULE.execute_single_action_windows = lambda item, _request, _root: {"status": "action_executed"}
        result = MODULE.execute_action_plan_with_adapter(
            request(),
            {"actions": [{"action": "right-click", "x": 10, "y": 20}, {"action": "hotkey", "value": "ctrl+l"}]},
            Path.cwd(),
        )
        assert result["status"] == "action_plan_completed", result
    finally:
        MODULE.current_adapter = original_adapter
        MODULE.execute_single_action_windows = original_execute

    purchase_request = request()
    purchase_request["allowed_actions"] = [*purchase_request["allowed_actions"], "click"]
    purchase_request["access_id"] = "purchase-primitive"
    purchase_plan = {
        "max_actions": 1,
        "actions": [{"action": "click", "target_description": "Buy $999"}],
    }
    blocked_purchase = MODULE.validate_action_plan(purchase_request, purchase_plan)
    assert blocked_purchase["status"] == "sensitive_action_blocked", blocked_purchase
    assert blocked_purchase["semantic_risk"] == "purchase", blocked_purchase

    policy = MODULE._policy_engine_module()
    current_instruction = "Buy the $999 test item on the explicitly named checkout page"
    authorization = policy.AuthorizationContext(
        authorized_actions=frozenset({"purchase"}),
        authorization_source="current_user_instruction",
        instruction_sha256=hashlib.sha256(current_instruction.encode("utf-8")).hexdigest(),
    )
    binding = MODULE.register_trusted_action_authorization(
        purchase_request, purchase_plan, authorization
    )
    assert binding["registered_risks"] == ["purchase"], binding
    original_adapter = MODULE.current_adapter
    original_execute = MODULE.execute_single_action_windows
    try:
        MODULE.current_adapter = lambda: {"adapter": "windows-ui-automation", "platform": "windows"}
        MODULE.execute_single_action_windows = lambda item, _request, _root: {"status": "action_executed"}
        with TemporaryDirectory(prefix="wuyong-chrome-purchase-") as purchase_tmp:
            allowed_purchase = MODULE.run_action_plan(
                purchase_request, purchase_plan, Path(purchase_tmp)
            )
        assert allowed_purchase["status"] == "action_plan_completed", allowed_purchase
    finally:
        MODULE.current_adapter = original_adapter
        MODULE.execute_single_action_windows = original_execute
    replayed_purchase = MODULE.validate_action_plan(purchase_request, purchase_plan)
    assert replayed_purchase["status"] == "sensitive_action_blocked", replayed_purchase

    credential_plan = {
        "max_actions": 1,
        "actions": [{"action": "click", "target_description": "Export raw token"}],
    }
    credential_block = MODULE.validate_action_plan(purchase_request, credential_plan)
    assert credential_block["status"] == "raw_credential_export_blocked", credential_block

    original_download = MODULE.download_file
    try:
        MODULE.download_file = lambda _request, _root: {"status": "download_finalized", "artifacts": ["manifest"]}
        finalized_action = MODULE.execute_single_action_windows(
            {"action": "download-file"}, request(), Path.cwd()
        )
        assert finalized_action["status"] == "action_executed", finalized_action
    finally:
        MODULE.download_file = original_download

    with TemporaryDirectory(prefix="wuyong-chrome-download-") as tmp:
        tmp_root = Path(tmp)
        downloads = tmp_root / "Downloads"
        artifacts = tmp_root / "artifacts"
        downloads.mkdir()
        artifacts.mkdir()
        stale = downloads / "release.zip"
        stale.write_bytes(b"stale")
        stale_request = request(downloads)
        stale_request["access_id"] = "stale-without-issued-locator"
        stale_result = MODULE.finalize_download(stale_request, None, artifacts)
        assert stale_result["status"] == "browser_download_started", stale_result
        stale.unlink()
        original_open = MODULE.open_url_with_adapter
        try:
            def fake_open(_request: dict) -> dict:
                (downloads / "release.zip").write_bytes(b"zip-content")
                return {"status": "chrome_url_opened_foreground"}

            MODULE.open_url_with_adapter = fake_open
            finalized = MODULE.download_file(request(downloads), artifacts)
        finally:
            MODULE.open_url_with_adapter = original_open
        assert finalized["status"] == "download_finalized", finalized
        assert finalized["sha256"], finalized
        assert Path(finalized["artifacts"][1]).read_bytes() == b"zip-content", finalized
        replayed_finalize = MODULE.finalize_download(request(downloads), None, artifacts)
        assert replayed_finalize["status"] == "download_policy_required", replayed_finalize

        pending_request = request(downloads)
        pending_request["access_id"] = "pending-current-locator"
        original_open = MODULE.open_url_with_adapter
        try:
            MODULE.open_url_with_adapter = lambda _request: {
                "status": "chrome_url_opened_foreground"
            }
            pending = MODULE.download_file(pending_request, artifacts)
        finally:
            MODULE.open_url_with_adapter = original_open
        assert pending["status"] == "browser_download_started", pending
        (downloads / "release.zip").write_bytes(b"late-download")
        late_finalized = MODULE.finalize_download(pending_request, None, artifacts)
        assert late_finalized["status"] == "download_finalized", late_finalized

        tampered_request = request(downloads)
        tampered_request["access_id"] = "tampered-locator"
        (downloads / "release.zip").unlink()
        original_open = MODULE.open_url_with_adapter
        try:
            MODULE.open_url_with_adapter = lambda _request: {
                "status": "chrome_url_opened_foreground"
            }
            tampered_pending = MODULE.download_file(tampered_request, artifacts)
        finally:
            MODULE.open_url_with_adapter = original_open
        assert tampered_pending["status"] == "browser_download_started", tampered_pending
        tampered_manifest_path = (
            MODULE.artifact_dir(artifacts, tampered_request) / "download-manifest.json"
        )
        tampered_manifest = MODULE.read_json(tampered_manifest_path)
        tampered_manifest["issued_locator"]["expected_filename"] = "other.zip"
        MODULE.write_json(tampered_manifest_path, tampered_manifest)
        tampered = MODULE.finalize_download(tampered_request, None, artifacts)
        assert tampered["status"] == "download_policy_required", tampered
        tampered_replay = MODULE.finalize_download(tampered_request, None, artifacts)
        assert tampered_replay["status"] == "download_policy_required", tampered_replay

        stale_same_id_request = request(downloads)
        stale_same_id_request["access_id"] = "stale-same-id"
        original_open = MODULE.open_url_with_adapter
        try:
            MODULE.open_url_with_adapter = lambda _request: {
                "status": "chrome_url_opened_foreground"
            }
            stale_same_id_pending = MODULE.download_file(stale_same_id_request, artifacts)
        finally:
            MODULE.open_url_with_adapter = original_open
        assert stale_same_id_pending["status"] == "browser_download_started", stale_same_id_pending
        MODULE._TRUSTED_DOWNLOAD_LOCATORS.clear()
        (downloads / "release.zip").write_bytes(b"stale-same-name")
        stale_same_id = MODULE.finalize_download(stale_same_id_request, None, artifacts)
        assert stale_same_id["status"] == "download_policy_required", stale_same_id

        second = tmp_root / "OtherDownloads"
        second.mkdir()
        (downloads / "release.zip").unlink()
        ambiguous_request = request(downloads)
        ambiguous_request["access_id"] = "ambiguous-download"
        ambiguous_request["download_search_roots"] = [str(downloads), str(second)]
        original_open = MODULE.open_url_with_adapter
        try:
            def fake_ambiguous_open(_request: dict) -> dict:
                (downloads / "release.zip").write_bytes(b"first")
                (second / "release.zip").write_bytes(b"second")
                return {"status": "chrome_url_opened_foreground"}

            MODULE.open_url_with_adapter = fake_ambiguous_open
            ambiguous = MODULE.download_file(ambiguous_request, artifacts)
        finally:
            MODULE.open_url_with_adapter = original_open
        assert ambiguous["status"] == "download_path_ambiguous", ambiguous
        assert "confirmation" not in str(ambiguous).lower(), ambiguous

    print("PASS chrome conservative gate cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
