#!/usr/bin/env python3
"""Offline skill prose observations and bounded revision checks; stdlib only."""
from __future__ import annotations

import argparse
from bisect import bisect_right
import hashlib
import json
from pathlib import Path
import re
import sys

# Keep the documented CLI read-only even when Python is invoked without -B.
sys.dont_write_bytecode = True
import naturalness_rules as rules
import english_prose as english


MAX_BYTES = 512 * 1024
MAX_FINDINGS = 100
SCENES = ("article", "personal", "engineering")
ADVICE = {
    **english.ADVICE,
    "assistant_residue": "文章正文直接进入内容；对话或必要边界说明可以保留。",
    "inflated_promotional_cluster": "说明具体主体、动作与已有结果；没有依据的意义评价可删。",
    "formulaic_structure_cluster": "按段落主旨组织衔接；必要的操作顺序和列表应保留。",
    "repetitive_opening_rhythm": "检查重复句首或对照句式是否承载区别，不必机械换同义词。",
    "translationese_cluster": "按本句实际含义重写；保留事实与必要限定。",
}


def _validate_text(text: str) -> None:
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError(f"input must be UTF-8 text of at most {MAX_BYTES} bytes")
    if "\x00" in text:
        raise ValueError("NUL is not supported in prose")


def _read(path: str) -> str:
    if path == "-":
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    else:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError(f"input exceeds {MAX_BYTES} bytes; split the document explicitly")
    text = raw.decode("utf-8")
    _validate_text(text)
    return text


def _digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _line_view(text: str) -> str:
    # Replace only lone CR, keeping every original character offset unchanged.
    return re.sub(r"\r(?!\n)", "\n", text)


def _merge(spans: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(set(spans)):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _explicit_ranges(text: str, protected_text: tuple[str, ...]) -> list[tuple[int, int]]:
    if len(protected_text) > 100:
        raise ValueError("at most 100 explicit protected passages are supported")
    result = []
    for passage in protected_text:
        if not isinstance(passage, str) or not passage or passage not in text:
            raise ValueError("each protected passage must be nonempty and occur in the original text")
        result.extend(match.span() for match in re.finditer(re.escape(passage), text))
    return result


def _anchors(text: str) -> list[tuple[int, int]]:
    # List numbering describes layout, not a factual quantity. All other numeric
    # and high-confidence identifier anchors retain the upstream conservative rule.
    numbering = tuple(match.span() for match in re.finditer(r"(?m)^\s*\d+[.)、]\s+", _line_view(text)))
    return [span for span in rules._lexical_fact_anchor_ranges(text)
            if not rules._span_is_protected(*span, numbering)]


def _literal_ranges(text: str) -> list[tuple[int, int]]:
    view = _line_view(text)
    structured = rules._protected_prose_ranges(view)
    spans = list(structured)
    # A Markdown link already provides its exact boundary. Treating its URL as
    # bare text would also freeze adjacent Chinese prose or emphasis markers.
    spans.extend(match.span() for match in re.finditer(r"https?://[^\s<>\"'，。；！？]+", view)
                 if not rules._span_is_protected(match.start(), match.start() + 1, structured))
    spans.extend(match.span() for match in re.finditer(r"\[\^?\d+(?:[,，–-]\d+)*\]", text))
    # Machine evidence must not disappear from an engineering report during polish.
    spans.extend(match.span() for match in re.finditer(
        r"(?m)^.*(?:系统时间：|\b(?:PASS|FAIL|SKIP|pass|fail|skip|unverified|blocked|partial|"
        r"waived_by_user|exit[_ ]code|returncode)\b).*$", view))
    return spans


def _format_warnings(text: str) -> list[dict]:
    unclosed: list[int] = []
    rules._closed_fenced_code_ranges(text, unclosed=unclosed)
    return [{"code": "unclosed_code_fence", "start": start,
             "detail": "Unclosed fence: following text is not proven to be prose; inspect before rewriting."}
            for start in unclosed]


def check(text: str, *, scene: str = "article", protected_text: tuple[str, ...] = ()) -> dict:
    """Observe wording clusters. Findings are editorial suggestions, not a gate."""
    _validate_text(text)
    if scene not in SCENES:
        raise ValueError("unknown scene")
    view = _line_view(text)
    protected = _merge(_literal_ranges(text) + _anchors(text) + _explicit_ranges(text, protected_text))
    starts = [start for start, _end in protected]

    def eligible(start: int, end: int) -> bool:
        index = bisect_right(starts, end - 1) - 1
        return index < 0 or protected[index][1] <= start

    def occurrences(patterns):
        return sorted({(tag, match.start(), match.end())
                       for tag, pattern in enumerate(patterns) for match in pattern.finditer(view)
                       if eligible(match.start(), match.end())}, key=lambda item: (item[1], item[2], item[0]))

    distinct, repeated, formulaic_limit, rhythm_limit = rules._naturalness_thresholds(
        "personal.diary" if scene == "personal" else "blog.fact_report", scene)
    found: list[tuple[str, int, int]] = []

    def add(code, items):
        found.extend((code, start, end) for _tag, start, end in items)

    # An assistant's actual response may legitimately describe what it can do.
    if scene != "engineering":
        add("assistant_residue", occurrences(rules._ASSISTANT_RESIDUE_PATTERNS))
    for code, patterns in (
        ("inflated_promotional_cluster", rules._INFLATED_PROMOTIONAL_PATTERNS),
        ("translationese_cluster", rules._TRANSLATIONESE_PATTERNS),
    ):
        items = occurrences(patterns)
        if len({item[0] for item in items}) >= distinct or len(items) >= repeated:
            add(code, items)
    # Explicit numbered instructions and engineering reports have valid sequence
    # markers. Prose observations elsewhere remain advisory rather than bans.
    if scene != "engineering":
        seen = set()
        for item in occurrences(rules._FORMULAIC_STRUCTURE_PATTERNS):
            line = view[view.rfind("\n", 0, item[1]) + 1:item[1]]
            if re.match(r"^\s*(?:[-+*]|\d+[.)、])\s+", line):
                continue
            seen.add(item[0])
            if len(seen) >= formulaic_limit:
                add("formulaic_structure_cluster", [item])
    openings = rules._sentence_opening_spans(view, rules._REPETITIVE_OPENING_PATTERNS, ())
    for items in (
        [item for item in openings if eligible(item[1], item[2])],
        occurrences(rules._REPETITIVE_RHYTHM_PATTERNS),
    ):
        groups: dict[int, list] = {}
        for item in items:
            groups.setdefault(item[0], []).append(item)
        for items in groups.values():
            add("repetitive_opening_rhythm", items[rhythm_limit - 1:])

    found.extend(english.observe(view, protected=protected, scene=scene))
    line_starts = [0] + [m.end() for m in re.finditer(r"\r\n?|\n", text)]
    all_findings = sorted(set(found), key=lambda item: (item[1], item[2], item[0]))
    findings = []
    for code, start, end in all_findings[:MAX_FINDINGS]:
        line = bisect_right(line_starts, start)
        findings.append({"code": code, "start": start, "end": end, "line": line,
                         "column": start - line_starts[line - 1] + 1,
                         "exact_text": text[start:end], "advice": ADVICE[code]})
    return {
        "schema_version": "natural-prose-observations/v1", "status": "ok",
        "scene": scene, "input_sha256": _digest(text),
        "style_status": "review_suggested" if findings else "no_observation",
        "findings": findings, "shown": len(findings), "total": len(all_findings),
        "truncated": len(all_findings) > MAX_FINDINGS,
        "protected_characters": sum(end - start for start, end in protected),
        "format_warnings": _format_warnings(text),
        "authorship_detection": False, "writing_quality": "unverified",
        "diagnostic_only": True, "semantic_preservation": "unverified",
        "limits": ["Finite Chinese and English wording heuristics; no AI-authorship score or quality proof.",
                   "Unannotated semantic facts require source-aware review; no automatic rewrite."],
    }


def compare(before: str, after: str, *, protected_text: tuple[str, ...] = ()) -> dict:
    """Compare ordered literal anchors, without claiming semantic equivalence."""
    _validate_text(before)
    _validate_text(after)
    _explicit_ranges(before, protected_text)  # Reject typos/absent contract passages.

    def signature(text):
        # Include explicit passages when present without rejecting their absence in
        # a candidate: absence is a real preservation violation, not an input error.
        explicit = [match.span() for passage in protected_text
                    for match in re.finditer(re.escape(passage), text)]
        unclosed = [(item["start"], len(text)) for item in _format_warnings(text)]
        spans = _merge(_literal_ranges(text) + _anchors(text) + explicit + unclosed)
        return [text[start:end] for start, end in spans]

    old, new = signature(before), signature(after)
    same = old == new
    index = next((i for i, pair in enumerate(zip(old, new)) if pair[0] != pair[1]), min(len(old), len(new)))
    return {
        "schema_version": "natural-prose-preservation/v1",
        "status": "pass" if same else "blocked",
        "before_sha256": _digest(before), "after_sha256": _digest(after),
        "oracle_scope": "ordered_protected_literals_and_lexical_anchors_only",
        "protected_before": len(old), "protected_after": len(new),
        "first_mismatch": None if same else {
            "index": index, "before": old[index] if index < len(old) else None,
            "after": new[index] if index < len(new) else None},
        "semantic_preservation": "unverified", "writing_quality": "unverified",
        "format_warnings": {"before": _format_warnings(before), "after": _format_warnings(after)},
        "limits": ["Names, negation, causality and fact-to-entity bindings need source-aware review.",
                   "Protect exact factual/constraint passages explicitly when byte preservation is required."],
    }


def main(argv: list[str] | None = None) -> int:
    # Keep CLI JSON/text usable through Windows pipes with a legacy code page.
    # Configure only command execution, never a caller importing these helpers.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    lint = commands.add_parser("check", help="read-only wording observations; '-' reads stdin")
    lint.add_argument("input")
    lint.add_argument("--scene", choices=SCENES, default="article")
    revision = commands.add_parser("compare", help="check protected literals before/after a wording-only edit")
    revision.add_argument("before")
    revision.add_argument("after")
    for command in (lint, revision):
        command.add_argument("--protect-file", help="UTF-8 JSON array of verbatim facts/constraints to protect")
        command.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args(argv)
    try:
        protected = ()
        if args.protect_file:
            values = json.loads(_read(args.protect_file))
            if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
                raise ValueError("protect-file must contain a JSON array of strings")
            protected = tuple(values)
        if args.command == "check":
            result = check(_read(args.input), scene=args.scene, protected_text=protected)
            code = 0  # A wording observation never becomes an execution/quality gate.
        else:
            if args.before == "-" and args.after == "-":
                raise ValueError("compare accepts stdin for at most one input")
            result = compare(_read(args.before), _read(args.after), protected_text=protected)
            code = 0 if result["status"] == "pass" else 1
    except (OSError, UnicodeError, ValueError) as exc:
        print(json.dumps({"status": "error", "detail": str(exc)}, ensure_ascii=False))
        return 2
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "check":
        print(f"{result['style_status']}: {result['shown']}/{result['total']} observations (not an authorship verdict)")
        for finding in result["findings"]:
            print(f"{finding['line']}:{finding['column']} {finding['code']} {finding['exact_text']} — {finding['advice']}")
        for warning in result["format_warnings"]:
            print(f"warning: {warning['code']}: {warning['detail']}")
    else:
        print(f"protected literals: {result['status']}; semantic preservation: unverified")
        if result["first_mismatch"] is not None:
            print(json.dumps(result["first_mismatch"], ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
