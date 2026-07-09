#!/usr/bin/env python3
"""Create context-compression correction proposals.

This helper is proposal-only. It never edits AGENTS.md, SKILL.md, or repository
rules directly.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


CASE_ALIASES = {
    "missing_details_after_compression": "missing_details_after_compression",
    "漏掉关键细节": "missing_details_after_compression",
    "missed_raw": "missed_raw",
    "你漏看了原文": "missed_raw",
    "cannot_compress": "cannot_compress",
    "这个不能压缩": "cannot_compress",
    "duplicate_agent_reads": "duplicate_agent_reads",
    "重复读同一批文件": "duplicate_agent_reads",
    "codereview_upstream_miss": "codereview_upstream_miss",
    "漏掉上下游影响": "codereview_upstream_miss",
    "resume_too_much_context": "resume_too_much_context",
    "加载太多无关上下文": "resume_too_much_context",
    "resume_missing_context": "resume_missing_context",
    "漏掉关键上下文": "resume_missing_context",
}
FEATURE_CASES = {"duplicate_agent_reads", "resume_too_much_context", "resume_missing_context"}
SENSITIVE_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|authorization|cookie)\b\s*[:=]\s*([^\s,;]+)"
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sanitize_text(value: Any, limit: int = 2000) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = SENSITIVE_RE.sub(r"\1=[REDACTED]", text)
    if len(text) > limit:
        text = text[:limit] + "\n...[TRUNCATED]"
    return text


def normalize_case(value: str) -> str:
    key = value.strip()
    if key in CASE_ALIASES:
        return CASE_ALIASES[key]
    lowered = key.lower().replace(" ", "_").replace("-", "_")
    return CASE_ALIASES.get(lowered, lowered or "missing_details_after_compression")


def self_improving_root(task_context_root: str | Path) -> Path:
    return Path(task_context_root) / "self-improving"


def ensure_root(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for name, header in {
        "corrections.md": "# Corrections\n\nContext compression correction proposals.\n\n",
        "feature-requests.md": "# Feature Requests\n\nContext intelligence feature proposals.\n\n",
    }.items():
        path = root / name
        if not path.exists():
            path.write_text(header, encoding="utf-8")


def proposal_id(case: str, message: str) -> str:
    digest = hashlib.sha1(f"{case}|{message}|{now_iso()}".encode("utf-8")).hexdigest()[:10]
    return f"CTX-CORR-{digest}"


def suggested_targets(case: str) -> list[dict[str, Any]]:
    base = [
        {
            "target": "project AGENTS.md proposal",
            "reason": "只有用户确认后才能把稳定规则写入 AGENTS.md",
            "requires_user_confirmation": True,
        },
        {
            "target": "related wuyong-* SKILL.md proposal",
            "reason": "如果是 skill 规则缺口，先形成提案，不直接改 skill",
            "requires_user_confirmation": True,
        },
    ]
    if case in {"cannot_compress", "missing_details_after_compression", "missed_raw"}:
        base.append(
            {
                "target": "CompressionRule proposal",
                "reason": "调整禁压或召回规则，避免摘要替代高风险原文",
                "requires_user_confirmation": True,
            }
        )
    if case in {"duplicate_agent_reads", "resume_too_much_context", "resume_missing_context"}:
        base.append(
            {
                "target": "context-budgeter strategy proposal",
                "reason": "调整 HOT/WARM/COLD 加载或 shared-memory 去重策略",
                "requires_user_confirmation": True,
            }
        )
    return base


def render_entry(
    *,
    case: str,
    message: str,
    task_id: str,
    run_id: str,
    agent_id: str,
    source_reference: str,
    artifact_link: str,
    related_skill: str,
) -> tuple[str, dict[str, Any]]:
    pid = proposal_id(case, message)
    targets = suggested_targets(case)
    proposal = {
        "proposal_id": pid,
        "case": case,
        "task_id": task_id,
        "run_id": run_id,
        "agent_id": agent_id,
        "source_reference": source_reference,
        "artifact_link": artifact_link,
        "related_skill": related_skill,
        "suggested_write_targets": targets,
        "suggested_compression_rule": case in {"cannot_compress", "missing_details_after_compression", "missed_raw"},
        "suggested_context_budgeter_adjustment": case in {"duplicate_agent_reads", "resume_too_much_context", "resume_missing_context"},
        "requires_user_confirmation": True,
        "direct_agents_md_write": False,
        "direct_skill_md_write": False,
    }
    entry = f"""## {pid}

**Created At**: {now_iso()}
**Case**: {case}
**Task ID**: {sanitize_text(task_id, 80)}
**Run ID**: {sanitize_text(run_id, 120)}
**Agent ID**: {sanitize_text(agent_id, 120)}
**Related Skill**: {sanitize_text(related_skill, 120)}
**Source Reference**: {sanitize_text(source_reference, 300)}
**Artifact Link**: {sanitize_text(artifact_link, 300)}
**Requires User Confirmation**: true
**Direct AGENTS.md Write**: false
**Direct SKILL.md Write**: false

### User / Failure Signal
{sanitize_text(message)}

### Closeout Suggestions
- 本次新增 correction: {pid}
- 是否建议写入项目 AGENTS.md: proposal-only, requires user confirmation
- 是否建议写入某个 skill 的 SKILL.md: proposal-only, requires user confirmation
- 是否建议新增 CompressionRule: {str(bool(proposal["suggested_compression_rule"])).lower()}
- 是否建议调整 context-budgeter 策略: {str(bool(proposal["suggested_context_budgeter_adjustment"])).lower()}

### Proposal Metadata
```json
{json.dumps(proposal, ensure_ascii=False, indent=2, sort_keys=True)}
```

"""
    return entry, proposal


def record(args: argparse.Namespace) -> dict[str, Any]:
    root = self_improving_root(args.task_context_root)
    ensure_root(root)
    case = normalize_case(args.case)
    entry, proposal = render_entry(
        case=case,
        message=args.message,
        task_id=args.task_id,
        run_id=args.run_id,
        agent_id=args.agent_id,
        source_reference=args.source_reference,
        artifact_link=args.artifact_link,
        related_skill=args.related_skill,
    )
    filename = "feature-requests.md" if case in FEATURE_CASES or args.kind == "feature" else "corrections.md"
    path = root / filename
    with path.open("a", encoding="utf-8") as handle:
        handle.write(entry)
    return {
        "status": "proposal-written",
        "proposal_id": proposal["proposal_id"],
        "case": case,
        "path": path.as_posix(),
        "suggested_write_targets": proposal["suggested_write_targets"],
        "direct_agents_md_write": False,
        "direct_skill_md_write": False,
    }


def summarize(args: argparse.Namespace) -> dict[str, Any]:
    root = self_improving_root(args.task_context_root)
    ensure_root(root)
    proposals: list[dict[str, str]] = []
    for filename in ("corrections.md", "feature-requests.md"):
        path = root / filename
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"^## (CTX-CORR-[^\n]+)\n(.*?)(?=^## |\Z)", text, re.M | re.S):
            body = match.group(2)
            case_match = re.search(r"^\*\*Case\*\*:\s*(.*)$", body, re.M)
            proposals.append(
                {
                    "proposal_id": match.group(1),
                    "case": case_match.group(1).strip() if case_match else "",
                    "path": path.as_posix(),
                }
            )
    return {
        "status": "summary",
        "proposal_count": len(proposals),
        "proposals": proposals,
        "closeout_note": "All proposals are proposal-only; AGENTS.md/SKILL.md changes require user confirmation.",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create context correction proposals")
    sub = parser.add_subparsers(dest="command", required=True)

    record_parser = sub.add_parser("record")
    record_parser.add_argument("--task-context-root", required=True)
    record_parser.add_argument("--case", required=True)
    record_parser.add_argument("--message", required=True)
    record_parser.add_argument("--task-id", default="")
    record_parser.add_argument("--run-id", default="")
    record_parser.add_argument("--agent-id", default="")
    record_parser.add_argument("--source-reference", default="")
    record_parser.add_argument("--artifact-link", default="")
    record_parser.add_argument("--related-skill", default="")
    record_parser.add_argument("--kind", choices=("correction", "feature"), default="correction")

    summary_parser = sub.add_parser("summary")
    summary_parser.add_argument("--task-context-root", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "record":
        result = record(args)
    elif args.command == "summary":
        result = summarize(args)
    else:
        raise AssertionError(args.command)
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
