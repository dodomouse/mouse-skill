#!/usr/bin/env python3
"""Gate claims that rely on compressed observations."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


FORBIDDEN_CONTENT_TYPES = {
    "diff_patch",
    "interface_definition",
    "protocol_fields",
    "database_schema",
    "config_file",
    "business_rule",
    "test_assertion",
    "security_policy",
    "review_evidence",
    "project_specific_business_chain",
    "sonodaq_business_chain",
}
HIGH_RISK_LEVELS = {"high", "critical"}
DIFF_SIGNAL_RE = re.compile(r"(?i)(\bgit\s+diff\b|\bdiff\b|@@|\.(?:diff|patch)\b)")
LINE_REF_RE = re.compile(
    r"(?i)(?:^|[\s\"'({\[])[\w./\\-]+\."
    r"(?:py|pyi|js|jsx|ts|tsx|go|rs|java|kt|cs|c|cc|cpp|h|hpp|sql|md|json|ya?ml|toml|ini|css|html)"
    r":\d+(?::\d+)?(?:\b|[-,)\]}])"
)


def load_claims(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    stripped = text.strip()
    if not stripped:
        return []
    if stripped.startswith("[") or stripped.startswith("{"):
        payload = json.loads(stripped)
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            if isinstance(payload.get("claims"), list):
                return [item for item in payload["claims"] if isinstance(item, dict)]
            return [payload]
    claims: list[dict[str, Any]] = []
    for line in stripped.splitlines():
        if line.strip():
            item = json.loads(line)
            if isinstance(item, dict):
                claims.append(item)
    return claims


def claim_id(claim: dict[str, Any]) -> str:
    return str(claim.get("claim_id") or claim.get("id") or claim.get("claim") or "<unknown>")


def evidence_refs(claim: dict[str, Any]) -> list[Any]:
    refs = claim.get("evidence_refs")
    if refs is None:
        refs = claim.get("evidence")
    if refs is None or refs == "":
        return []
    if isinstance(refs, list):
        return refs
    return [refs]


def ref_has_raw_link(ref: Any) -> bool:
    if isinstance(ref, dict):
        return bool(ref.get("artifact_link") or ref.get("source_reference"))
    text = str(ref)
    return "ARTIFACT_ROOT" in text or "source_reference=" in text or "artifact_link=" in text


def claim_has_raw_link(claim: dict[str, Any]) -> bool:
    if claim.get("artifact_link") or claim.get("source_reference"):
        return True
    return any(ref_has_raw_link(ref) for ref in evidence_refs(claim))


def is_summary_only(claim: dict[str, Any]) -> bool:
    if claim.get("summary_only") is True:
        return True
    source = str(claim.get("evidence_source", claim.get("source_type", ""))).lower()
    if source in {"summary", "compressed_summary", "compressed_observation"} and not claim_has_raw_link(claim):
        return True
    return False


def ref_has_code_review_detail(ref: Any) -> bool:
    if isinstance(ref, dict):
        for key in ("diff_ref", "line_range", "line", "line_number"):
            if ref.get(key):
                return True
        text = json.dumps(
            {
                "artifact_link": ref.get("artifact_link", ""),
                "source_reference": ref.get("source_reference", ""),
                "ref": ref.get("ref", ""),
                "path": ref.get("path", ""),
            },
            ensure_ascii=False,
        )
    else:
        text = str(ref)
    return bool(DIFF_SIGNAL_RE.search(text) or LINE_REF_RE.search(text))


def has_code_review_detail(claim: dict[str, Any]) -> bool:
    if claim.get("diff_ref") or claim.get("line_range") or claim.get("line"):
        return bool(claim.get("trigger_condition") or claim.get("trigger"))
    refs = evidence_refs(claim)
    has_diff_or_line = any(ref_has_code_review_detail(ref) for ref in refs)
    return has_diff_or_line and bool(claim.get("trigger_condition") or claim.get("trigger"))


def evaluate(claims: list[dict[str, Any]]) -> dict[str, Any]:
    missing_raw_evidence: list[str] = []
    summary_only_risk: list[str] = []
    forbidden_compression_violation: list[str] = []
    recall_required_before_final: list[str] = []
    affected_claims: list[str] = []

    for claim in claims:
        cid = claim_id(claim)
        content_type = str(claim.get("content_type", "unknown"))
        risk_level = str(claim.get("risk_level", "medium"))
        status = str(claim.get("compression_status", claim.get("status", "")))
        refs = evidence_refs(claim)
        has_raw = claim_has_raw_link(claim)

        if not refs:
            missing_raw_evidence.append(f"{cid}: missing evidence_refs")
        elif not has_raw:
            missing_raw_evidence.append(f"{cid}: evidence_refs do not include artifact_link/source_reference")

        if risk_level in HIGH_RISK_LEVELS and (is_summary_only(claim) or not has_raw):
            summary_only_risk.append(f"{cid}: high-risk claim cannot rely on summary-only evidence")

        if content_type in FORBIDDEN_CONTENT_TYPES and status == "compressed":
            forbidden_compression_violation.append(f"{cid}: forbidden content type was compressed")
        if content_type in FORBIDDEN_CONTENT_TYPES and is_summary_only(claim):
            forbidden_compression_violation.append(f"{cid}: forbidden content type has summary-only evidence")

        if content_type in {"diff_patch", "review_evidence"} or str(claim.get("claim_type", "")) == "code_review":
            if not has_code_review_detail(claim):
                missing_raw_evidence.append(f"{cid}: code review claim needs diff/line/trigger condition")

        if content_type in {"business_rule", "project_specific_business_chain", "sonodaq_business_chain"} and not has_raw:
            missing_raw_evidence.append(f"{cid}: business rule claim needs source")

        if risk_level in HIGH_RISK_LEVELS and not has_raw:
            recall_required_before_final.append(f"{cid}: recall raw evidence before final")
        if claim.get("recall_required_before_final") is True:
            recall_required_before_final.append(f"{cid}: claim requested recall before final")

    for bucket in (
        missing_raw_evidence,
        summary_only_risk,
        forbidden_compression_violation,
        recall_required_before_final,
    ):
        for item in bucket:
            cid = item.split(":", 1)[0]
            if cid not in affected_claims:
                affected_claims.append(cid)

    passed = not (missing_raw_evidence or summary_only_risk or forbidden_compression_violation)
    return {
        "passed": passed,
        "missing_raw_evidence": missing_raw_evidence,
        "summary_only_risk": summary_only_risk,
        "forbidden_compression_violation": forbidden_compression_violation,
        "recall_required_before_final": recall_required_before_final,
        "affected_claims": affected_claims,
    }


def render_markdown(result: dict[str, Any]) -> str:
    def compact(key: str) -> str:
        value = result[key]
        return "[]" if not value else json.dumps(value, ensure_ascii=False)

    return "\n".join(
        [
            "# Evidence Compression Gate",
            "",
            f"* passed: {str(bool(result['passed'])).lower()}",
            f"* missing_raw_evidence: {compact('missing_raw_evidence')}",
            f"* summary_only_risk: {compact('summary_only_risk')}",
            f"* forbidden_compression_violation: {compact('forbidden_compression_violation')}",
            f"* recall_required_before_final: {compact('recall_required_before_final')}",
            f"* affected_claims: {compact('affected_claims')}",
        ]
    ) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check claims against compressed evidence policy")
    parser.add_argument("--claims-file", required=True)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    claims = load_claims(Path(args.claims_file))
    result = evaluate(claims)
    if args.format == "json":
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write(render_markdown(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
