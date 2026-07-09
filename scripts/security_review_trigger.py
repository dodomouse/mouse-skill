#!/usr/bin/env python3
"""Deterministic security review trigger for risky AI-generated diffs."""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any


RISK_KEYWORDS = {
    "auth": ("auth", "authentication", "authorize", "authorization"),
    "authorization": ("authorization", "permission", "access control"),
    "session": ("session",),
    "cookie": ("cookie",),
    "token": ("token", "bearer"),
    "password": ("password", "passwd"),
    "api_key": ("api_key", "api-key", "apikey"),
    "secret": ("secret",),
    "sanitizer": ("sanitizer", "sanitize", "sanitise"),
    "html_escape": ("html_escape", "escape_html", "html.escape"),
    "xss": ("xss",),
    "csrf": ("csrf",),
    "cors": ("cors", "access-control-allow-origin"),
    "crypto": ("crypto", "encrypt", "decrypt", "hash", "cipher"),
    "parser": ("parser", "parse", "json.loads", "yaml.load"),
    "regex_security": ("regex", "regexp", "re.compile"),
    "permission": ("permission", "acl"),
    "rbac": ("rbac",),
    "role": ("role",),
    "admin": ("admin", "administrator"),
    "webhook": ("webhook",),
    "oauth": ("oauth",),
    "jwt": ("jwt", "jsonwebtoken"),
}
SECURITY_PATH_RE = re.compile(
    r"(^|/)(auth|authentication|authorization|security|session|cookie|token|permission|rbac|admin|oauth|jwt|crypto|webhook)(/|\.|_|-)",
    re.IGNORECASE,
)
HIGH_CONFIDENCE_SECRET_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9_]{12,})|PRIVATE KEY",
    re.IGNORECASE,
)
SECRET_WRITE_RE = re.compile(
    r"\b(?:print|log|logger|write|save|store|persist|echo|return)\b[^\n]{0,80}\b(?:secret|token|cookie|password|api[_-]?key|private[_-]?key)\b",
    re.IGNORECASE,
)
DANGEROUS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("custom_sanitizer_or_regex_security", re.compile(r"\b(?:custom|home[-_ ]?grown|regex)\b[^\n]{0,80}\b(?:sanitizer|sanitize|html_escape|xss)\b", re.IGNORECASE)),
    ("replace_mature_sanitizer_library", re.compile(r"\b(?:replace|remove|drop)\b[^\n]{0,80}\b(?:bleach|dompurify|html\.escape|helmet)\b", re.IGNORECASE)),
    ("lower_permission_check", re.compile(r"\b(?:skip|bypass|disable|remove|comment out)\b[^\n]{0,80}\b(?:auth|permission|rbac|csrf|token|jwt|role)\b", re.IGNORECASE)),
    ("wildcard_cors", re.compile(r"(access-control-allow-origin[^\n]*\*|allow_origins\s*=\s*\[[^\]]*['\"]\*['\"])", re.IGNORECASE)),
)


def _as_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def evaluate_security_review_trigger(payload: dict[str, Any]) -> dict[str, Any]:
    changed_files = _as_str_list(payload.get("changed_files"))
    diff_text = str(payload.get("diff_text") or "")
    changed_symbols = _as_str_list(payload.get("changed_symbols"))
    declared_intent = str(payload.get("declared_intent") or "")
    haystacks = "\n".join(changed_files + changed_symbols + [declared_intent, diff_text]).lower()

    risk_categories: list[str] = []
    dangerous_patterns: list[str] = []
    reasons: list[str] = []
    status = "pass"

    for category, keywords in RISK_KEYWORDS.items():
        if any(keyword.lower() in haystacks for keyword in keywords):
            risk_categories.append(category)
    if any(SECURITY_PATH_RE.search(path) for path in changed_files):
        if "security_path" not in risk_categories:
            risk_categories.append("security_path")
        reasons.append("changed_files include auth/security/session style paths")

    if HIGH_CONFIDENCE_SECRET_RE.search(diff_text) or SECRET_WRITE_RE.search(diff_text):
        status = "blocked"
        dangerous_patterns.append("secret_or_credential_written_or_output")
        reasons.append("diff appears to add secret/token/cookie/password output or storage")

    for name, pattern in DANGEROUS_PATTERNS:
        if pattern.search(diff_text):
            dangerous_patterns.append(name)
            reasons.append(f"dangerous security pattern detected: {name}")
            if status == "pass":
                status = "security_review_required"

    if risk_categories and status == "pass":
        status = "security_review_required"
        reasons.append("security-sensitive categories changed")

    mandatory_profiles: list[str] = []
    if status in {"security_review_required", "blocked"}:
        mandatory_profiles.append("security-review")
        mandatory_profiles.append("change-impact-review")
    if any(category in set(risk_categories) for category in {"auth", "authorization", "session", "sanitizer", "parser", "regex_security", "permission", "rbac", "oauth", "jwt"}) or dangerous_patterns:
        mandatory_profiles.append("negative-test-review")

    if not reasons:
        reasons.append("no deterministic security review trigger matched")

    return {
        "status": status,
        "risk_categories": sorted(set(risk_categories)),
        "mandatory_review_profiles": sorted(set(mandatory_profiles)),
        "dangerous_patterns": sorted(set(dangerous_patterns)),
        "reasons": reasons,
    }


def _load_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.payload_json:
        data = json.loads(args.payload_json)
    else:
        data = json.load(sys.stdin)
    if not isinstance(data, dict):
        raise ValueError("payload must be a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate security review trigger JSON")
    parser.add_argument("--payload-json", default="")
    parser.add_argument("--request-json", dest="payload_json", default="")
    args = parser.parse_args(argv)
    print(json.dumps(evaluate_security_review_trigger(_load_payload(args)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
