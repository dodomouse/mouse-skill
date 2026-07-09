#!/usr/bin/env python3
"""Manage lightweight Wuyong self-improving memory."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "0.1"
TZ_CST = timezone(timedelta(hours=8), name="CST")
DEFAULT_TASK_CONTEXT_DIRNAME = "wuyong-task-context"
CUSTOM_TASK_CONTEXT_DIRNAME = "wuyong-context-task"
TASK_CONTEXT_ROOT_DIRNAMES = {
    DEFAULT_TASK_CONTEXT_DIRNAME,
    CUSTOM_TASK_CONTEXT_DIRNAME,
    f".{DEFAULT_TASK_CONTEXT_DIRNAME}",
    f".{CUSTOM_TASK_CONTEXT_DIRNAME}",
}
SELF_IMPROVING_DIRNAME = "self-improving"
MAX_TEXT_CHARS = 4000
MAX_RECENT_CORRECTIONS = 50
ENTRY_PREFIXES = {
    "correction": "CORR",
    "error": "ERR",
    "feature": "FEAT",
    "reflection": "REFL",
}
BASE_FILES = {
    "memory.md": "# HOT Memory\n\nKeep this file short. Load it by default at task start.\n\n",
    "corrections.md": "# Corrections\n\nRecent user corrections and reusable avoidance directives.\n\n",
    "errors.md": "# Errors\n\nSanitized command, tool, test, dependency, and environment failures.\n\n",
    "feature-requests.md": "# Feature Requests\n\nLong-lived capability requests raised by the user.\n\n",
    "reflections.md": "# Reflections\n\nTask-end self-reflections and reusable lessons.\n\n",
    "index.md": "# Self-Improving Index\n\n",
}
SUBDIRS = ("projects", "domains", "archive")
SKILL_UPDATE_KEYWORDS = (
    "skill",
    "skill.md",
    "prompt pack",
    "prompt-pack",
    "routing matrix",
    "routing-matrix",
    "selftest",
    "self-test",
    "capability",
    "registry",
    "aiskill",
    "wizard",
    "audit",
    "规则缺陷",
    "技能",
    "路由",
    "自检",
    "提示词",
    "能力元数据",
    "版本索引",
    "更新aiskill",
    "更新 aiskill",
)
SKILL_UPDATE_AREAS = {
    "resume-protocol-gap",
    "task-continuation",
    "progress-cadence",
    "verification-gap",
    "evidence-gap",
    "safety-boundary",
    "context-miss",
    "benchmark-gap",
}


class MemoryToolError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def cst_now() -> datetime:
    return datetime.now(TZ_CST)


def now_display() -> str:
    return cst_now().strftime("%Y-%m-%d %H:%M:%S CST")


def is_task_context_root(path: Path) -> bool:
    return (
        path.name in TASK_CONTEXT_ROOT_DIRNAMES
        or (path / "registry").exists()
        or (path / "tasks").exists()
    )


def resolve_configured_task_root(value: str) -> Path:
    configured = Path(value).expanduser()
    if is_task_context_root(configured):
        return configured
    return configured / CUSTOM_TASK_CONTEXT_DIRNAME


def codex_home() -> Path:
    value = os.environ.get("CODEX_HOME")
    if value:
        return Path(value).expanduser()
    if os.name == "nt":
        user_home = os.environ.get("USERPROFILE") or os.environ.get("HOME") or str(Path.home())
    else:
        user_home = str(Path.home())
    return Path(user_home).expanduser() / ".codex"


def resolve_memory_root(args: argparse.Namespace) -> tuple[Path, str]:
    memory_root = getattr(args, "memory_root", None)
    if memory_root:
        return Path(memory_root).expanduser(), "argument:--memory-root"
    task_root = getattr(args, "task_context_root", None)
    if task_root:
        return resolve_configured_task_root(task_root) / SELF_IMPROVING_DIRNAME, "argument:--task-context-root"
    env_memory = os.environ.get("WUYONG_SELF_IMPROVING_ROOT")
    if env_memory:
        return Path(env_memory).expanduser(), "env:WUYONG_SELF_IMPROVING_ROOT"
    for env_name in ("WUYONG_TASK_CONTEXT_ROOT", "TASK_CONTEXT_ROOT"):
        value = os.environ.get(env_name)
        if value:
            return resolve_configured_task_root(value) / SELF_IMPROVING_DIRNAME, f"env:{env_name}"
    codex = os.environ.get("CODEX_HOME")
    if codex:
        return Path(codex).expanduser() / DEFAULT_TASK_CONTEXT_DIRNAME / SELF_IMPROVING_DIRNAME, "env:CODEX_HOME"
    return codex_home() / DEFAULT_TASK_CONTEXT_DIRNAME / SELF_IMPROVING_DIRNAME, "home-fallback"


def sanitize_text(value: Any, limit: int = MAX_TEXT_CHARS) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    patterns = [
        (
            re.compile(r"(?is)-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----"),
            "[REDACTED_PRIVATE_KEY]",
        ),
        (
            re.compile(r"(?i)\b(authorization)\s*:\s*bearer\s+[A-Za-z0-9._~+/=-]+"),
            r"\1: Bearer [REDACTED]",
        ),
        (
            re.compile(r"(?i)\b(cookie|set-cookie)\s*:\s*[^\n]+"),
            r"\1: [REDACTED]",
        ),
        (
            re.compile(
                r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|apikey|private[_-]?key|"
                r"access[_-]?key|refresh[_-]?token)\b\s*[:=]\s*([^\s,;]+)"
            ),
            r"\1=[REDACTED]",
        ),
        (
            re.compile(r"(?i)\b(mysql|postgres(?:ql)?|redis)://([^:\s/@]+):([^@\s]+)@"),
            r"\1://\2:[REDACTED]@",
        ),
        (
            re.compile(r"(?i)\b(jdbc:(?:mysql|postgresql)://[^?\s]+[?;].*?\bpassword=)([^;&\s]+)"),
            r"\1[REDACTED]",
        ),
        (
            re.compile(r"\b(glpat|gh[pousr]|github_pat)_[A-Za-z0-9_]{16,}\b"),
            "[REDACTED_TOKEN]",
        ),
    ]
    for pattern, replacement in patterns:
        text = pattern.sub(replacement, text)
    if len(text) > limit:
        text = text[:limit] + "\n...[TRUNCATED]"
    return text


def safe_slug(value: str, default: str = "default") -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "-", value.strip().lower()).strip("-._")
    return slug or default


def tags_text(value: str) -> str:
    tags = [safe_slug(item, "") for item in re.split(r"[, ]+", value or "") if safe_slug(item, "")]
    return ", ".join(tags)


def fingerprint(kind: str, scope: str, area: str, summary: str, pattern_key: str = "") -> str:
    if pattern_key.strip():
        raw = pattern_key.strip().lower()
    else:
        normalized = re.sub(r"\s+", " ", sanitize_text(summary, 512).strip().lower())
        raw = f"{kind}|{scope}|{area}|{normalized}"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{safe_slug(area, 'general')}.{digest}"


def ensure_root(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for name, header in BASE_FILES.items():
        path = root / name
        if not path.exists():
            path.write_text(header, encoding="utf-8")
    for name in SUBDIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
    update_index(root)


def append_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)


def count_entries(path: Path, prefix: str) -> int:
    if not path.exists():
        return 0
    return len(re.findall(rf"^## {re.escape(prefix)}-", path.read_text(encoding="utf-8"), re.M))


def next_id(root: Path, kind: str) -> str:
    prefix = ENTRY_PREFIXES[kind]
    date = cst_now().strftime("%Y%m%d")
    stamp = cst_now().strftime("%H%M%S")
    total = 0
    for filename in ("corrections.md", "errors.md", "feature-requests.md", "reflections.md"):
        total += len(re.findall(rf"^## {prefix}-{date}-", (root / filename).read_text(encoding="utf-8"), re.M))
    return f"{prefix}-{date}-{stamp}-{total + 1:03d}"


def split_entries(text: str, prefix: str) -> tuple[str, list[str]]:
    matches = list(re.finditer(rf"^## {re.escape(prefix)}-[^\n]*\n", text, re.M))
    if not matches:
        return text, []
    header = text[: matches[0].start()]
    entries = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        entries.append(text[match.start() : end])
    return header, entries


def field_value(entry: str, field: str) -> str:
    match = re.search(rf"^\*\*{re.escape(field)}\*\*:\s*(.*)$", entry, re.M)
    return match.group(1).strip() if match else ""


def find_duplicate(path: Path, fp: str, prefix: str) -> tuple[int, str] | None:
    if not path.exists():
        return None
    _header, entries = split_entries(path.read_text(encoding="utf-8"), prefix)
    for index, entry in enumerate(entries):
        if field_value(entry, "Fingerprint") == fp:
            return index, entry
    return None


def promotion_suggestions(recurrence_count: int, scope: str) -> list[dict[str, str]]:
    suggestions: list[dict[str, str]] = []
    if recurrence_count >= 2:
        suggestions.append(
            {
                "target": "project memory",
                "reason": "同类 correction 重复出现 >= 2 次",
                "requires_user_confirmation": "true",
            }
        )
    if recurrence_count >= 3:
        suggestions.append(
            {
                "target": "HOT memory",
                "reason": "同类 correction 重复出现 >= 3 次",
                "requires_user_confirmation": "true",
            }
        )
    if scope == "global":
        suggestions.append(
            {
                "target": "global proposal",
                "reason": "global scope 只能 proposal-first",
                "requires_user_confirmation": "true",
            }
        )
    return suggestions


def first_wuyong_skill_name(*values: str) -> str:
    for value in values:
        match = re.search(r"\bwuyong-[a-z0-9-]+\b", value or "")
        if match:
            return match.group(0)
    return ""


def skill_update_assessment(args: argparse.Namespace, recurrence_count: int) -> dict[str, Any]:
    combined = " ".join(
        (
            getattr(args, "summary", ""),
            getattr(args, "details", ""),
            getattr(args, "suggested_action", ""),
            getattr(args, "skill_route", ""),
            getattr(args, "tags", ""),
            getattr(args, "proposed_aiskill_update", ""),
            getattr(args, "selftest_gap", ""),
        )
    )
    normalized = combined.lower()
    area = safe_slug(getattr(args, "area", ""), "other")
    mode = getattr(args, "skill_issue", "auto")
    related_skill = sanitize_text(
        getattr(args, "affected_skill", "")
        or first_wuyong_skill_name(getattr(args, "skill_route", ""), combined)
        or getattr(args, "skill_route", ""),
        120,
    )
    signals: list[str] = []
    if related_skill:
        signals.append("related skill route or affected skill present")
    if area in SKILL_UPDATE_AREAS:
        signals.append(f"correction area may indicate skill rule gap: {area}")
    matched_keywords = [keyword for keyword in SKILL_UPDATE_KEYWORDS if keyword in normalized or keyword in combined]
    if matched_keywords:
        signals.append("skill update keyword matched: " + ", ".join(matched_keywords[:5]))
    if getattr(args, "proposed_aiskill_update", ""):
        signals.append("explicit aiskill update proposal provided")
    if getattr(args, "selftest_gap", ""):
        signals.append("explicit selftest gap provided")

    if mode == "yes":
        is_candidate = True
        assessment_status = "yes"
    elif mode == "no":
        is_candidate = False
        assessment_status = "no"
    else:
        is_candidate = bool(signals)
        assessment_status = "yes" if is_candidate else "no"

    suggested_changes: list[str] = []
    if is_candidate:
        target = related_skill or "related wuyong skill"
        suggested_changes = [
            f"检查并更新 {target}/SKILL.md 中导致本次纠错的规则缺口",
            "同步相关 prompt pack / references / templates，避免只改记忆不改触发规则",
            "补充 deterministic selftest，覆盖这次 correction 能暴露的问题",
            "如修改了 repo-managed skill 行为，同步 VERSION、wuyong-skill-versions.md 和 skill.capability.json",
        ]
        if getattr(args, "proposed_aiskill_update", ""):
            suggested_changes.insert(0, sanitize_text(args.proposed_aiskill_update, 500))
        if recurrence_count >= 2:
            suggested_changes.append("该 correction 已重复出现，优先生成 project rule 或 HOT memory proposal")
    return {
        "status": "recommended" if is_candidate else "not-needed",
        "is_skill_defect_candidate": assessment_status,
        "related_skill": related_skill or "review-required",
        "recurrence_count": recurrence_count,
        "signals": signals,
        "should_update_aiskill": "proposal-only" if is_candidate else "no",
        "suggested_aiskill_changes": suggested_changes,
        "selftest_update_needed": "yes" if is_candidate else "no",
        "selftest_gap": sanitize_text(getattr(args, "selftest_gap", ""), 500),
        "suggested_commands": [
            "python3 scripts/wuyong_skill_versions.py verify",
            "python3 scripts/run_self_improving_selftest.py",
            "python3 scripts/audit_skill_cluster.py --include-v1-8",
            "python3 scripts/run_all_checks.py --format json --no-composite-audit",
        ]
        if is_candidate
        else [],
        "requires_user_confirmation": "true" if is_candidate else "false",
    }


def update_duplicate(path: Path, prefix: str, duplicate_index: int, note: str) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    header, entries = split_entries(text, prefix)
    entry = entries[duplicate_index]
    current_raw = field_value(entry, "Recurrence Count") or "1"
    try:
        current = int(current_raw)
    except ValueError:
        current = 1
    updated_count = current + 1
    if re.search(r"^\*\*Recurrence Count\*\*:", entry, re.M):
        entry = re.sub(r"^\*\*Recurrence Count\*\*:.*$", f"**Recurrence Count**: {updated_count}", entry, flags=re.M)
    else:
        entry = entry.replace("\n### Summary\n", f"\n**Recurrence Count**: {updated_count}\n\n### Summary\n", 1)
    if re.search(r"^\*\*Last Seen\*\*:", entry, re.M):
        entry = re.sub(r"^\*\*Last Seen\*\*:.*$", f"**Last Seen**: {now_display()}", entry, flags=re.M)
    else:
        entry = entry.replace("\n### Summary\n", f"\n**Last Seen**: {now_display()}\n\n### Summary\n", 1)
    entry += f"\n### Duplicate Update\n- **Seen**: {now_display()}\n- **Note**: {sanitize_text(note, 1000)}\n"
    entries[duplicate_index] = entry
    path.write_text(header + "".join(entries), encoding="utf-8")
    return {
        "status": "duplicate-updated",
        "recurrence_count": updated_count,
        "promotion_suggestions": promotion_suggestions(updated_count, field_value(entry, "Scope")),
    }


def archive_old_corrections(root: Path) -> None:
    path = root / "corrections.md"
    text = path.read_text(encoding="utf-8")
    header, entries = split_entries(text, "CORR")
    if len(entries) <= MAX_RECENT_CORRECTIONS:
        return
    old = entries[: len(entries) - MAX_RECENT_CORRECTIONS]
    kept = entries[len(entries) - MAX_RECENT_CORRECTIONS :]
    archive = root / "archive" / "corrections-archive.md"
    if not archive.exists():
        archive.write_text("# Archived Corrections\n\n", encoding="utf-8")
    append_text(archive, "\n".join(old) + "\n")
    path.write_text(header + "".join(kept), encoding="utf-8")


def record_correction(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    ensure_root(root)
    summary = sanitize_text(args.summary)
    area = safe_slug(args.area, "other")
    scope = args.scope
    fp = fingerprint("correction", scope, area, summary, args.pattern_key)
    path = root / "corrections.md"
    duplicate = find_duplicate(path, fp, "CORR")
    if duplicate:
        result = update_duplicate(path, "CORR", duplicate[0], summary)
        result["aiskill_update_suggestion"] = skill_update_assessment(args, result["recurrence_count"])
        update_index(root)
        result.update({"memory_root": str(root), "fingerprint": fp})
        return result
    entry_id = next_id(root, "correction")
    logged = now_display()
    aiskill_update = skill_update_assessment(args, 1)
    entry = f"""## {entry_id}

**Logged**: {logged}
**Priority**: {sanitize_text(args.priority, 80)}
**Scope**: {scope}
**Status**: active
**Area**: {area}
**Source**: user_feedback
**Project**: {safe_slug(args.project, "")}
**Task Type**: {sanitize_text(args.task_type, 80)}
**Skill Route**: {sanitize_text(args.skill_route, 120)}
**Run ID**: {sanitize_text(args.run_id, 120)}
**Fingerprint**: {fp}
**Recurrence Count**: 1
**First Seen**: {logged}
**Last Seen**: {logged}
**Redaction Status**: sanitized

### Summary
{summary}

### Details
{sanitize_text(args.details)}

### Suggested Action
{sanitize_text(args.suggested_action)}

### Skill Defect Assessment
- **Is Skill Defect Candidate**: {aiskill_update["is_skill_defect_candidate"]}
- **Related Skill**: {aiskill_update["related_skill"]}
- **Should Update Aiskill**: {aiskill_update["should_update_aiskill"]}
- **Selftest Update Needed**: {aiskill_update["selftest_update_needed"]}
- **Requires User Confirmation**: {aiskill_update["requires_user_confirmation"]}

### Aiskill Update Suggestion
{json.dumps(aiskill_update, ensure_ascii=False, indent=2)}

### Tags
{tags_text(args.tags)}

"""
    append_text(path, entry)
    archive_old_corrections(root)
    update_index(root)
    return {
        "status": "logged",
        "entry_id": entry_id,
        "memory_root": str(root),
        "path": str(path),
        "fingerprint": fp,
        "promotion_suggestions": promotion_suggestions(1, scope),
        "aiskill_update_suggestion": aiskill_update,
    }


def record_error(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    ensure_root(root)
    entry_id = next_id(root, "error")
    path = root / "errors.md"
    entry = f"""## {entry_id}

**Logged**: {now_display()}
**Command**: {sanitize_text(args.command, 500)}
**Exit Code**: {sanitize_text(args.exit_code, 80)}
**Area**: {safe_slug(args.area, "environment")}
**Status**: {sanitize_text(args.status, 80)}
**Project**: {safe_slug(args.project, "")}
**Run ID**: {sanitize_text(args.run_id, 120)}
**Redaction Status**: sanitized

### Symptom
{sanitize_text(args.symptom)}

### Context
{sanitize_text(args.context)}

### Diagnosis
{sanitize_text(args.diagnosis)}

### Suggested Fix
{sanitize_text(args.suggested_fix)}

### Sanitized Output
```text
{sanitize_text(args.output)}
```

"""
    append_text(path, entry)
    update_index(root)
    return {"status": "logged", "entry_id": entry_id, "memory_root": str(root), "path": str(path)}


def record_feature(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    ensure_root(root)
    entry_id = next_id(root, "feature")
    path = root / "feature-requests.md"
    entry = f"""## {entry_id}

**Logged**: {now_display()}
**Priority**: {sanitize_text(args.priority, 80)}
**Status**: {sanitize_text(args.status, 80)}
**Area**: {safe_slug(args.area, "general")}
**Project**: {safe_slug(args.project, "")}
**Run ID**: {sanitize_text(args.run_id, 120)}
**Redaction Status**: sanitized

### Request
{sanitize_text(args.request)}

### Rationale
{sanitize_text(args.rationale)}

### Suggested Implementation
{sanitize_text(args.suggested_implementation)}

"""
    append_text(path, entry)
    update_index(root)
    return {"status": "logged", "entry_id": entry_id, "memory_root": str(root), "path": str(path)}


def record_reflection(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    ensure_root(root)
    entry_id = next_id(root, "reflection")
    path = root / "reflections.md"
    entry = f"""## {entry_id}

**Task**: {sanitize_text(args.task, 300)}
**Result**: {sanitize_text(args.result, 80)}
**Area**: {safe_slug(args.area, "codex-skill")}
**Logged**: {now_display()}
**Project**: {safe_slug(args.project, "")}
**Run ID**: {sanitize_text(args.run_id, 120)}
**Redaction Status**: sanitized

### What Happened
{sanitize_text(args.what_happened)}

### What Went Wrong
{sanitize_text(args.what_went_wrong)}

### What Should Be Reused
{sanitize_text(args.what_should_be_reused)}

### Promotion Candidate
{sanitize_text(args.promotion_candidate)}

### Follow-up
{sanitize_text(args.follow_up)}

"""
    append_text(path, entry)
    update_index(root)
    return {"status": "logged", "entry_id": entry_id, "memory_root": str(root), "path": str(path)}


def entry_summaries(path: Path, prefix: str, limit: int, status_filter: str = "") -> list[dict[str, str]]:
    if not path.exists():
        return []
    _header, entries = split_entries(path.read_text(encoding="utf-8"), prefix)
    rows: list[dict[str, str]] = []
    for entry in entries:
        status = field_value(entry, "Status")
        if status_filter and status_filter not in status:
            continue
        title = entry.splitlines()[0].removeprefix("## ").strip()
        summary_match = re.search(r"### (?:Summary|Symptom|Request|What Happened)\n(.*?)(?:\n### |\Z)", entry, re.S)
        summary = re.sub(r"\s+", " ", summary_match.group(1)).strip() if summary_match else ""
        rows.append(
            {
                "id": title,
                "status": status,
                "priority": field_value(entry, "Priority"),
                "area": field_value(entry, "Area"),
                "summary": sanitize_text(summary, 240),
                "recurrence_count": field_value(entry, "Recurrence Count"),
            }
        )
    return rows[-limit:]


def load_rule_lines(path: Path, limit: int = 20) -> list[str]:
    if not path.exists():
        return []
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line == "---":
            continue
        if line.startswith(("-", "*")):
            line = line.lstrip("-* ").strip()
        if line:
            lines.append(sanitize_text(line, 240))
        if len(lines) >= limit:
            break
    return lines


def unresolved_errors(root: Path, limit: int) -> list[dict[str, str]]:
    rows = entry_summaries(root / "errors.md", "ERR", limit=100)
    unresolved = [row for row in rows if row.get("status") in {"unresolved", "recurring", ""}]
    return unresolved[-limit:]


def high_priority_corrections(root: Path, limit: int) -> list[dict[str, str]]:
    rows = entry_summaries(root / "corrections.md", "CORR", limit=100)
    selected = [
        row
        for row in rows
        if row.get("priority", "").lower() in {"high", "critical", "p0", "p1"}
        or row.get("recurrence_count", "1").isdigit()
        and int(row.get("recurrence_count", "1") or "1") >= 2
    ]
    return selected[-limit:]


def preflight(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    ensure_root(root)
    project = safe_slug(args.project, "")
    domains = [safe_slug(item, "") for item in args.domain if safe_slug(item, "")]
    loaded: list[dict[str, str]] = []
    must_obey: list[str] = []
    hot_rules = load_rule_lines(root / "memory.md", limit=args.limit)
    loaded.append({"file": str(root / "memory.md"), "tier": "HOT", "reason": "default task-start load"})
    must_obey.extend(hot_rules)
    project_rules: list[str] = []
    if project:
        project_path = root / "projects" / f"{project}.md"
        project_rules = load_rule_lines(project_path, limit=args.limit)
        if project_rules:
            loaded.append({"file": str(project_path), "tier": "WARM", "reason": f"project match: {project}"})
            must_obey.extend(project_rules)
    domain_rules: list[str] = []
    for domain in domains:
        domain_path = root / "domains" / f"{domain}.md"
        rules = load_rule_lines(domain_path, limit=args.limit)
        if rules:
            loaded.append({"file": str(domain_path), "tier": "WARM", "reason": f"domain match: {domain}"})
            domain_rules.extend(rules)
            must_obey.extend(rules)
    recent_corrections = high_priority_corrections(root, args.limit)
    for row in recent_corrections:
        if row.get("summary"):
            must_obey.append(row["summary"])
    errors = unresolved_errors(root, args.limit)
    for row in errors:
        if row.get("summary"):
            must_obey.append(f"Unresolved error to avoid/recover: {row['summary']}")
    compact_must_obey = []
    for item in must_obey:
        if item and item not in compact_must_obey:
            compact_must_obey.append(item)
        if len(compact_must_obey) >= args.limit:
            break
    return {
        "status": "loaded",
        "memory_root": str(root),
        "loaded": loaded,
        "hot_memory": {"rules": len(hot_rules), "path": str(root / "memory.md")},
        "project_memory": {"project": project, "rules": len(project_rules)},
        "domain_memory": {"domains": domains, "rules": len(domain_rules)},
        "recent_corrections": recent_corrections,
        "unresolved_errors": errors,
        "cold_loaded": False,
        "must_obey": compact_must_obey,
        "summary": (
            f"HOT memory: {len(hot_rules)} rules; project memory: {len(project_rules)} rules; "
            f"recent corrections: {len(recent_corrections)}; unresolved errors: {len(errors)}"
        ),
    }


def count_run_entries(path: Path, prefix: str, run_id: str) -> int:
    if not path.exists():
        return 0
    _header, entries = split_entries(path.read_text(encoding="utf-8"), prefix)
    if not run_id:
        return len(entries)
    marker = f"**Run ID**: {run_id}"
    return sum(1 for entry in entries if marker in entry)


def all_promotion_candidates(root: Path) -> list[dict[str, str]]:
    rows = entry_summaries(root / "corrections.md", "CORR", limit=200)
    candidates: list[dict[str, str]] = []
    for row in rows:
        count_raw = row.get("recurrence_count") or "1"
        try:
            recurrence = int(count_raw)
        except ValueError:
            recurrence = 1
        for suggestion in promotion_suggestions(recurrence, ""):
            candidates.append(
                {
                    "entry_id": row["id"],
                    "summary": row["summary"],
                    "target": suggestion["target"],
                    "reason": suggestion["reason"],
                }
            )
    return candidates


def postflight(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    ensure_root(root)
    counts = {
        "corrections": count_run_entries(root / "corrections.md", "CORR", args.run_id),
        "errors": count_run_entries(root / "errors.md", "ERR", args.run_id),
        "feature_requests": count_run_entries(root / "feature-requests.md", "FEAT", args.run_id),
        "reflections": count_run_entries(root / "reflections.md", "REFL", args.run_id),
    }
    return {
        "status": "postflight-ready",
        "memory_root": str(root),
        "run_id": args.run_id,
        "new_learnings": counts,
        "new_learnings_total": sum(counts.values()),
        "promotion_candidates": all_promotion_candidates(root),
        "unresolved_errors": unresolved_errors(root, args.limit),
        "self_reflection_required": True,
        "checklist": [
            "本次是否有用户纠正？",
            "本次是否出现命令/工具失败？",
            "是否发现新的项目约束？",
            "是否有经验值得沉淀？",
            "是否有规则应该晋升到 HOT / 项目级记忆？",
            "是否需要生成回归检查？",
            "是否需要更新 AGENTS.md / README / skill 文档？",
        ],
    }


def update_index(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    projects = sorted(path.name for path in (root / "projects").glob("*.md")) if (root / "projects").exists() else []
    domains = sorted(path.name for path in (root / "domains").glob("*.md")) if (root / "domains").exists() else []
    data = {
        "updated": now_display(),
        "memory_root": str(root),
        "hot": {"file": "memory.md", "rules": len(load_rule_lines(root / "memory.md", limit=1000))},
        "warm": {"projects": projects, "domains": domains},
        "cold": {"archive_dir": "archive", "loaded_by_default": False},
        "entries": {
            "corrections": count_entries(root / "corrections.md", "CORR"),
            "errors": count_entries(root / "errors.md", "ERR"),
            "feature_requests": count_entries(root / "feature-requests.md", "FEAT"),
            "reflections": count_entries(root / "reflections.md", "REFL"),
        },
    }
    text = (
        "# Self-Improving Index\n\n"
        f"- Updated: {data['updated']}\n"
        f"- Memory root: {data['memory_root']}\n"
        f"- HOT: memory.md ({data['hot']['rules']} rules)\n"
        f"- WARM projects: {len(projects)}\n"
        f"- WARM domains: {len(domains)}\n"
        "- COLD: archive/ (not loaded by default)\n\n"
        "## Counts\n\n"
        f"- corrections: {data['entries']['corrections']}\n"
        f"- errors: {data['entries']['errors']}\n"
        f"- feature_requests: {data['entries']['feature_requests']}\n"
        f"- reflections: {data['entries']['reflections']}\n"
    )
    (root / "index.md").write_text(text, encoding="utf-8")


def emit_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--memory-root", default="", help="Exact self-improving memory root")
    parser.add_argument("--task-context-root", default="", help="TASK_CONTEXT_ROOT parent or resolved root")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Wuyong self-improving memory tool")
    add_common(parser)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")

    p_corr = sub.add_parser("log-correction")
    p_corr.add_argument("--summary", required=True)
    p_corr.add_argument("--details", default="")
    p_corr.add_argument("--suggested-action", default="")
    p_corr.add_argument("--priority", default="high")
    p_corr.add_argument("--scope", choices=("project", "domain", "global", "current-run", "task-type", "skill-route"), default="project")
    p_corr.add_argument("--area", default="other")
    p_corr.add_argument("--project", default="")
    p_corr.add_argument("--task-type", default="")
    p_corr.add_argument("--skill-route", default="")
    p_corr.add_argument("--skill-issue", choices=("auto", "yes", "no"), default="auto")
    p_corr.add_argument("--affected-skill", default="")
    p_corr.add_argument("--proposed-aiskill-update", default="")
    p_corr.add_argument("--selftest-gap", default="")
    p_corr.add_argument("--tags", default="")
    p_corr.add_argument("--pattern-key", default="")
    p_corr.add_argument("--run-id", default="")

    p_err = sub.add_parser("log-error")
    p_err.add_argument("--command", required=True)
    p_err.add_argument("--exit-code", default="")
    p_err.add_argument("--area", default="environment")
    p_err.add_argument("--status", choices=("unresolved", "resolved", "recurring"), default="unresolved")
    p_err.add_argument("--symptom", required=True)
    p_err.add_argument("--context", default="")
    p_err.add_argument("--diagnosis", default="")
    p_err.add_argument("--suggested-fix", default="")
    p_err.add_argument("--output", default="")
    p_err.add_argument("--project", default="")
    p_err.add_argument("--run-id", default="")

    p_feat = sub.add_parser("log-feature")
    p_feat.add_argument("--request", required=True)
    p_feat.add_argument("--rationale", default="")
    p_feat.add_argument("--suggested-implementation", default="")
    p_feat.add_argument("--priority", default="medium")
    p_feat.add_argument("--status", choices=("proposed", "accepted", "implemented", "rejected"), default="proposed")
    p_feat.add_argument("--area", default="general")
    p_feat.add_argument("--project", default="")
    p_feat.add_argument("--run-id", default="")

    p_refl = sub.add_parser("log-reflection")
    p_refl.add_argument("--task", required=True)
    p_refl.add_argument("--result", choices=("completed", "partial", "failed"), default="completed")
    p_refl.add_argument("--area", default="codex-skill")
    p_refl.add_argument("--what-happened", default="")
    p_refl.add_argument("--what-went-wrong", default="")
    p_refl.add_argument("--what-should-be-reused", default="")
    p_refl.add_argument("--promotion-candidate", default="")
    p_refl.add_argument("--follow-up", default="")
    p_refl.add_argument("--project", default="")
    p_refl.add_argument("--run-id", default="")

    p_pre = sub.add_parser("preflight")
    p_pre.add_argument("--project", default="")
    p_pre.add_argument("--domain", action="append", default=[])
    p_pre.add_argument("--task", default="")
    p_pre.add_argument("--limit", type=int, default=8)

    p_post = sub.add_parser("postflight")
    p_post.add_argument("--run-id", default="")
    p_post.add_argument("--limit", type=int, default=8)

    p_sanitize = sub.add_parser("sanitize")
    p_sanitize.add_argument("--text", required=True)
    return parser


def run(args: argparse.Namespace) -> int:
    root, source = resolve_memory_root(args)
    if args.cmd == "sanitize":
        emit_json({"status": "sanitized", "text": sanitize_text(args.text)})
        return 0
    if args.cmd == "init":
        ensure_root(root)
        emit_json({"status": "initialized", "memory_root": str(root), "root_source": source})
    elif args.cmd == "log-correction":
        emit_json(record_correction(root, args))
    elif args.cmd == "log-error":
        emit_json(record_error(root, args))
    elif args.cmd == "log-feature":
        emit_json(record_feature(root, args))
    elif args.cmd == "log-reflection":
        emit_json(record_reflection(root, args))
    elif args.cmd == "preflight":
        emit_json(preflight(root, args))
    elif args.cmd == "postflight":
        emit_json(postflight(root, args))
    else:
        raise MemoryToolError("unknown-command", args.cmd)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except MemoryToolError as exc:
        emit_json({"status": "error", "error": {"code": exc.code, "message": exc.message}})
        return 1
    except OSError as exc:
        emit_json({"status": "error", "error": {"code": "os-error", "message": str(exc)}})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
