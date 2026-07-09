#!/usr/bin/env python3
"""Selftest for shared Supervisor safety helpers."""

from __future__ import annotations

import tempfile
import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SAFETY_PATH = ROOT / "wuyong-task-wizard" / "supervisor" / "safety.py"


spec = importlib.util.spec_from_file_location("supervisor_safety", SAFETY_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("could not load supervisor safety module")
safety = importlib.util.module_from_spec(spec)
spec.loader.exec_module(safety)

REDACTED_PREVIEW = safety.REDACTED_PREVIEW
ensure_inside = safety.ensure_inside
is_sensitive_path = safety.is_sensitive_path
redact_if_sensitive_preview = safety.redact_if_sensitive_preview
result_contains_sensitive_path = safety.result_contains_sensitive_path
scan_secrets = safety.scan_secrets


SECRET_TEXTS = (
    "sk-12345678",
    "ghp_12345678",
    "-----BEGIN PRIVATE KEY-----",
    "Authorization: Bearer abcdefghi",
    "access_token=fake",
    "refresh_token: fake",
    "api_key=fake",
    "client_secret: fake",
    "password: fake",
    "token: fake",
    "secret: fake",
    "cookie=fake",
)


def main() -> int:
    problems: list[str] = []
    for text in SECRET_TEXTS:
        findings = scan_secrets({"summary": text}, raw_text=text)
        if not findings:
            problems.append(f"secret marker not detected: {text.split()[0]}")
        rendered = str(findings)
        if "fake" in rendered or "abcdefghi" in rendered:
            problems.append("secret finding echoed a secret value")
        redacted = redact_if_sensitive_preview(text)
        if not redacted.get("redacted") or redacted.get("text") != REDACTED_PREVIEW:
            problems.append(f"preview was not redacted for {text.split()[0]}")

    for path in (".env", "config/secrets.json", "tmp/private_key.pem", "var/credentials/local.json"):
        if not is_sensitive_path(path) or not result_contains_sensitive_path(path):
            problems.append(f"sensitive path not detected: {path}")

    with tempfile.TemporaryDirectory(prefix="supervisor-safety-") as tmp:
        base = Path(tmp) / "session"
        inside = base / "evidence" / "report.md"
        inside.parent.mkdir(parents=True)
        inside.write_text("plain markdown", encoding="utf-8")
        try:
            ensure_inside(base, inside)
        except ValueError as exc:
            problems.append(f"inside path rejected: {exc}")
        try:
            ensure_inside(base, Path(tmp) / "outside.txt")
            problems.append("outside path was accepted")
        except ValueError:
            pass

    normal = redact_if_sensitive_preview("# Markdown\n\nNo sensitive marker here.")
    if normal.get("redacted"):
        problems.append("ordinary Markdown preview was falsely redacted")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} supervisor safety selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
