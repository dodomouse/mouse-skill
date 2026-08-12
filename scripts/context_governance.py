#!/usr/bin/env python3
"""Deterministic context-cost, invocation, pointer and prompt-governance audit."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parent.parent
POINTERS = Path("registry/context-pointers.json")
VOCABULARY = Path("registry/vocabulary.json")
BASELINE = Path("registry/context-cost-baseline.json")
MODULE_REGISTRY = Path("wuyong-task-wizard/internal-modules/registry.json")
REQUIRED_USER_ENTRIES = {
    "wuyong-task-wizard",
    "wuyong-task-resume",
    "wuyong-code-map",
    "wuyong-business-map",
    "wuyong-business-knowledge",
}
OVERLAP_VALUES = {"none", "low", "medium", "high", "unknown"}
DELTA_VALUES = {"not_measured", "unknown", "measured"}
VOCABULARY_STATUS = {"stable", "candidate", "deprecated"}
TOKEN_ESTIMATE_DIVISOR = 4


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def normalized_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def load_json(root: Path, path: Path) -> dict[str, Any]:
    return json.loads(normalized_text(root / path))


def extract_registry(root: Path) -> dict[str, Any]:
    text = normalized_text(root / "wuyong-skill-versions.md")
    match = re.search(r"```json\n(.*?)\n```", text, re.S)
    if not match:
        raise ValueError("wuyong-skill-versions.md has no JSON registry")
    return json.loads(match.group(1))


def frontmatter_description(text: str) -> str:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not match:
        return ""
    for line in match.group(1).splitlines():
        if line.startswith("description:"):
            return line.split(":", 1)[1].strip().strip("\"'")
    return ""


def tokens_estimate(text: str) -> int:
    return math.ceil(len(text) / TOKEN_ESTIMATE_DIVISOR)


def sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def invocation_class(invocation: dict[str, Any]) -> str:
    if invocation.get("internal_only") is True:
        return "INTERNAL_ONLY"
    if invocation.get("user_entry") is True and invocation.get("model_discoverable") is True:
        return "USER_ENTRY+MODEL_DISCOVERABLE"
    if invocation.get("user_entry") is True:
        return "USER_ENTRY"
    if invocation.get("model_discoverable") is True:
        return "MODEL_DISCOVERABLE"
    return "UNREACHABLE"


def classify_instruction(text: str) -> str:
    value = " ".join(text.strip().split()).lower()
    if not value:
        return "domain_specific"
    if any(token in value for token in ("commit", "push", "publish", "force push", "凭据", "授权", "不可逆", "用户明确")):
        return "authorization_boundary"
    if any(token in value for token in ("no_touch", "path boundary", "仓库外", "路径边界", "scope", "actual diff")):
        return "deterministic_guardrail"
    if any(token in value for token in ("evidence", "oracle", "verification", "exit code", "pass", "证据", "验证")):
        return "evidence_requirement"
    if any(token in value for token in ("immutable", "append-only", "cas", "lease", "state invariant", "状态机", "不可修改", "确定性拒绝")):
        return "deterministic_guardrail"
    generic = (
        "be careful",
        "analyze first",
        "think thoroughly",
        "review your work",
        "understand the task",
        "use best practices",
        "仔细分析",
        "深入思考",
        "理解任务",
        "审查你的工作",
    )
    if any(phrase in value for phrase in generic):
        return "likely_noop"
    return "domain_specific"


def audit_instruction_candidates(text: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), 1):
        category = classify_instruction(line)
        if category == "likely_noop":
            findings.append({"line": line_number, "category": category, "text": line.strip()})
    return findings


def duplicate_instruction_count(texts: Iterable[str]) -> int:
    seen: dict[str, int] = {}
    for text in texts:
        for paragraph in re.split(r"\n\s*\n", text):
            normalized = re.sub(r"\s+", " ", paragraph.strip().lower())
            if len(normalized) >= 80 and not normalized.startswith(("```", "#")):
                seen[normalized] = seen.get(normalized, 0) + 1
    return sum(count - 1 for count in seen.values() if count > 1)


def environment_cache_candidates(text: str) -> list[dict[str, Any]]:
    patterns = (
        re.compile(r"(?:共|count:)\s*\d+\s*(?:个|skills?|modules?)", re.I),
        re.compile(r"startup_required_files\s*:", re.I),
        re.compile(r"runtime_modules_loaded\s*:", re.I),
        re.compile(r"task_id_created\s*:", re.I),
    )
    findings = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if any(pattern.search(line) for pattern in patterns):
            findings.append({"line": line_number, "text": line.strip(), "action": "manual_review_only"})
    return findings


def validate_pointer_graph(entries: list[dict[str, Any]], problems: list[str], skill: str) -> None:
    paths = {str(item.get("path") or "") for item in entries}
    graph: dict[str, list[str]] = {}
    for item in entries:
        path = str(item.get("path") or "")
        deps = item.get("depends_on", [])
        if not isinstance(deps, list):
            problems.append(f"{skill}: {path} depends_on must be an array")
            deps = []
        graph[path] = [str(value) for value in deps]
        for dep in graph[path]:
            if dep not in paths:
                problems.append(f"{skill}: {path} depends on unknown reference {dep}")
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visiting:
            problems.append(f"{skill}: circular reference dependency at {node}")
            return
        if node in visited:
            return
        visiting.add(node)
        for dep in graph.get(node, []):
            visit(dep)
        visiting.remove(node)
        visited.add(node)

    for node in sorted(graph):
        visit(node)


def validate_vocabulary(root: Path, data: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    terms = data.get("terms")
    if not isinstance(terms, list):
        return ["registry/vocabulary.json: terms must be an array"]
    names: set[str] = set()
    aliases: dict[str, str] = {}
    owner_terms: dict[tuple[str, str], int] = {}
    for item in terms:
        if not isinstance(item, dict):
            problems.append("registry/vocabulary.json: term entries must be objects")
            continue
        term = str(item.get("term") or "")
        owner = str(item.get("owner") or "")
        status = item.get("status")
        if not term or term in names:
            problems.append(f"vocabulary term is empty or duplicated: {term!r}")
        names.add(term)
        if status not in VOCABULARY_STATUS:
            problems.append(f"{term}: invalid vocabulary status")
        if not owner or not (root / owner).is_file():
            problems.append(f"{term}: unknown owner {owner!r}")
        key = (term.casefold(), owner)
        owner_terms[key] = owner_terms.get(key, 0) + 1
        if owner_terms[key] > 1:
            problems.append(f"{term}: duplicate canonical owner")
        for alias in item.get("aliases", []):
            normalized = str(alias).casefold()
            previous = aliases.get(normalized)
            if previous and previous != term:
                problems.append(f"vocabulary alias conflict: {alias!r} maps to {previous!r} and {term!r}")
            if normalized == term.casefold():
                problems.append(f"{term}: circular/self alias {alias!r}")
            aliases[normalized] = term
        if status == "deprecated" and not item.get("avoid"):
            problems.append(f"{term}: deprecated term must declare avoid/replacement guidance")
    return problems


def validate_governance(name: str, capability: dict[str, Any], problems: list[str]) -> None:
    governance = capability.get("governance")
    if not isinstance(governance, dict):
        problems.append(f"{name}: governance metadata is missing")
        return
    overlap = governance.get("native_capability_overlap")
    deterministic = governance.get("deterministic_value")
    if overlap not in OVERLAP_VALUES:
        problems.append(f"{name}: invalid native_capability_overlap")
    if deterministic not in OVERLAP_VALUES - {"unknown"} | {"unknown"}:
        problems.append(f"{name}: invalid deterministic_value")
    behavior = governance.get("behavior_delta")
    if not isinstance(behavior, dict) or behavior.get("measurement_status") not in DELTA_VALUES:
        problems.append(f"{name}: invalid behavior_delta measurement status")
    if isinstance(behavior, dict) and behavior.get("measurement_status") != "measured":
        forbidden = {"success_rate", "rework_rate", "tool_calls", "context_cost"} & set(behavior)
        if forbidden:
            problems.append(f"{name}: unmeasured behavior_delta must not contain fabricated metrics")


def audit(root: Path = ROOT) -> dict[str, Any]:
    registry = extract_registry(root)
    pointer_data = load_json(root, POINTERS)
    baseline = load_json(root, BASELINE)
    vocabulary = load_json(root, VOCABULARY)
    pointer_skills = pointer_data.get("skills", {})
    problems: list[str] = []
    warnings: list[str] = []
    skills: list[dict[str, Any]] = []
    for item in sorted(registry.get("skills", []), key=lambda row: str(row.get("name") or "")):
        name = str(item.get("name") or "")
        skill_dir = root / str(item.get("path") or "")
        skill_md = skill_dir / "SKILL.md"
        capability = json.loads(normalized_text(skill_dir / "skill.capability.json"))
        text = normalized_text(skill_md)
        description = frontmatter_description(text)
        invocation = capability.get("invocation")
        if not isinstance(invocation, dict):
            problems.append(f"{name}: invocation metadata is missing")
            invocation = {}
        flags = [invocation.get(key) for key in ("user_entry", "model_discoverable", "internal_only")]
        if not all(isinstance(flag, bool) for flag in flags):
            problems.append(f"{name}: invocation flags must be boolean")
        if invocation.get("internal_only") is True and (invocation.get("user_entry") or invocation.get("model_discoverable")):
            problems.append(f"{name}: internal_only conflicts with public invocation")
        direct = capability.get("routing", {}).get("direct_activation", {}).get("allowed")
        if direct is True and invocation.get("user_entry") is not True:
            problems.append(f"{name}: direct activation requires user_entry")
        if name in REQUIRED_USER_ENTRIES and invocation.get("user_entry") is not True:
            problems.append(f"{name}: required USER_ENTRY capability is not user callable")
        validate_governance(name, capability, problems)

        entries = pointer_skills.get(name)
        if not isinstance(entries, list):
            problems.append(f"{name}: pointer manifest entry is missing")
            entries = []
        validate_pointer_graph(entries, problems, name)
        declared_paths: list[str] = []
        conditional_texts: list[str] = []
        for pointer in entries:
            path = str(pointer.get("path") or "")
            declared_paths.append(path)
            if not path or not str(pointer.get("load_when") or "").strip() or not str(pointer.get("role") or "").strip():
                problems.append(f"{name}: invalid context pointer {path!r}")
                continue
            target = root / path
            try:
                target.resolve().relative_to(root.resolve())
            except ValueError:
                problems.append(f"{name}: reference escapes repository: {path}")
                continue
            if not target.is_file():
                problems.append(f"{name}: missing reference {path}")
                continue
            conditional_texts.append(normalized_text(target))
        actual_refs = sorted(
            path.relative_to(root).as_posix()
            for path in (skill_dir / "references").rglob("*")
            if path.is_file()
        ) if (skill_dir / "references").is_dir() else []
        if sorted(declared_paths) != actual_refs:
            missing = sorted(set(actual_refs) - set(declared_paths))
            extra = sorted(set(declared_paths) - set(actual_refs))
            if missing:
                problems.append(f"{name}: orphan references: {missing}")
            if extra:
                problems.append(f"{name}: pointer manifest has non-reference paths: {extra}")
        if re.search(r"(?:读取|read|load).{0,30}(?:all|所有|全部).{0,30}references[/\\*]", text, re.I):
            problems.append(f"{name}: startup read-all references regression")

        catalog_text = description if invocation.get("model_discoverable") is True else ""
        always_bytes = len(text.encode("utf-8")) + len(catalog_text.encode("utf-8"))
        always_tokens = tokens_estimate(text) + tokens_estimate(catalog_text)
        conditional_bytes = sum(len(value.encode("utf-8")) for value in conditional_texts)
        conditional_tokens = sum(tokens_estimate(value) for value in conditional_texts)
        baseline_row = baseline.get("skills", {}).get(name, {})
        delta_bytes = always_bytes - int(baseline_row.get("always_loaded_bytes", 0))
        delta_tokens = always_tokens - int(baseline_row.get("always_loaded_tokens_estimate", 0))
        regression_threshold = max(256, math.ceil(int(baseline_row.get("always_loaded_bytes", 0)) * 0.05))
        if delta_bytes > regression_threshold:
            problems.append(f"{name}: always-loaded context regression {delta_bytes} bytes exceeds {regression_threshold}")
        noop = audit_instruction_candidates(text)
        cache = environment_cache_candidates(text)
        skills.append({
            "skill": name,
            "context_cost": {
                "always_loaded_files": [skill_md.relative_to(root).as_posix()] + (["catalog:description"] if catalog_text else []),
                "always_loaded_bytes": always_bytes,
                "always_loaded_tokens_estimate": always_tokens,
                "activation_skill_md_bytes": len(text.encode("utf-8")),
                "activation_skill_md_tokens_estimate": tokens_estimate(text),
                "catalog_description_bytes": len(catalog_text.encode("utf-8")),
                "catalog_description_tokens_estimate": tokens_estimate(catalog_text),
                "pointer_count": len(entries),
                "conditional_reference_count": len(conditional_texts),
                "conditional_bytes": conditional_bytes,
                "conditional_tokens_estimate": conditional_tokens,
                "duplicated_instruction_count": duplicate_instruction_count([text, *conditional_texts]),
                "environment_cache_candidate_count": len(cache),
                "native_capability_overlap_count": len(noop),
                "estimate_note": f"ceil(Unicode codepoints/{TOKEN_ESTIMATE_DIVISOR}); comparison metric, not tokenizer oracle",
            },
            "delta_from_baseline": {
                "always_loaded_bytes": delta_bytes,
                "always_loaded_tokens_estimate": delta_tokens,
                "regression_threshold_bytes": regression_threshold,
                "regression": delta_bytes > regression_threshold,
            },
            "invocation": {**invocation, "classification": invocation_class(invocation)},
            "governance": {
                "likely_noop_candidates": noop,
                "environment_cache_candidates": cache,
                "retirement_candidate": capability.get("governance", {}).get("native_capability_overlap") == "high" and capability.get("governance", {}).get("deterministic_value") == "low",
            },
        })

    module_registry = load_json(root, MODULE_REGISTRY)
    modules: list[dict[str, Any]] = []
    for item in sorted(module_registry.get("modules", []), key=lambda row: str(row.get("module_id") or "")):
        module_id = str(item.get("module_id") or "")
        capability_path = root / str(item.get("capability") or "")
        capability = json.loads(normalized_text(capability_path))
        invocation = capability.get("invocation")
        if invocation != {"internal_only": True, "model_discoverable": False, "user_entry": False}:
            problems.append(f"{module_id}: internal module invocation must be INTERNAL_ONLY")
            invocation = invocation if isinstance(invocation, dict) else {}
        validate_governance(module_id, capability, problems)
        modules.append({"module": module_id, "invocation": {**invocation, "classification": invocation_class(invocation)}})

    problems.extend(validate_vocabulary(root, vocabulary))
    return {
        "status": "FAIL" if problems else ("WARN" if warnings else "PASS"),
        "metric_version": "1.0",
        "baseline": BASELINE.as_posix(),
        "skills": skills,
        "modules": modules,
        "problems": problems,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("json", "text"), default="text")
    parser.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = parser.parse_args()
    result = audit(Path(args.root))
    if args.format == "json":
        print(stable_json(result), end="")
    else:
        print(result["status"])
        for item in result["skills"]:
            cost = item["context_cost"]
            delta = item["delta_from_baseline"]
            print(f"{item['skill']}: always={cost['always_loaded_bytes']}B/{cost['always_loaded_tokens_estimate']}t conditional={cost['conditional_bytes']}B pointers={cost['pointer_count']} delta={delta['always_loaded_bytes']}B")
        if result["problems"]:
            print("problems:")
            for problem in result["problems"]:
                print(f"- {problem}")
    return 0 if result["status"] in {"PASS", "WARN"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
