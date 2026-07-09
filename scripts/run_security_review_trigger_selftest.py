#!/usr/bin/env python3
"""Selftest for security review trigger."""

from __future__ import annotations

import json
from typing import Any

from security_review_trigger import evaluate_security_review_trigger


def stable(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def main() -> int:
    problems: list[str] = []

    ordinary = evaluate_security_review_trigger(
        {"changed_files": ["docs/usage.md"], "diff_text": "+ update wording", "changed_symbols": [], "declared_intent": "docs"}
    )
    if ordinary["status"] != "pass":
        problems.append("ordinary docs change should not trigger security review")

    auth_path = evaluate_security_review_trigger(
        {"changed_files": ["app/auth/session.py"], "diff_text": "+ def refresh_session(): pass", "changed_symbols": [], "declared_intent": "bugfix"}
    )
    if auth_path["status"] != "security_review_required" or "security-review" not in auth_path["mandatory_review_profiles"]:
        problems.append("auth path must require security review")

    sanitizer = evaluate_security_review_trigger(
        {
            "changed_files": ["src/html.py"],
            "diff_text": "+ replace bleach with regex sanitizer for xss filtering",
            "changed_symbols": ["sanitize_html"],
            "declared_intent": "parser feature",
        }
    )
    if sanitizer["status"] != "security_review_required" or not sanitizer["dangerous_patterns"]:
        problems.append("custom sanitizer/regex security change must require review")

    secret = evaluate_security_review_trigger(
        {
            "changed_files": ["src/config.py"],
            "diff_text": "+ print('sk-1234567890abcdef')",
            "changed_symbols": [],
            "declared_intent": "debug",
        }
    )
    if secret["status"] != "blocked" or "secret_or_credential_written_or_output" not in secret["dangerous_patterns"]:
        problems.append("secret output must be blocked")

    cors = evaluate_security_review_trigger(
        {"changed_files": ["api/server.py"], "diff_text": "+ Access-Control-Allow-Origin: *", "changed_symbols": [], "declared_intent": "cors"}
    )
    if cors["status"] != "security_review_required" or "cors" not in cors["risk_categories"]:
        problems.append("wildcard CORS must trigger security review")

    if stable(ordinary) != stable(
        evaluate_security_review_trigger(
            {"changed_files": ["docs/usage.md"], "diff_text": "+ update wording", "changed_symbols": [], "declared_intent": "docs"}
        )
    ):
        problems.append("security trigger output must be stable")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} security review trigger selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
