#!/usr/bin/env python3
"""Original, finite English prose observations; no rewrite or authorship verdict."""
from __future__ import annotations

from bisect import bisect_right
import re


ADVICE = {
    "english_assistant_wrapper": "独立文稿中复核助手式外壳；邮件礼貌用语、真实对话和必要边界说明可以保留。",
    "english_significance_cluster": "复核密集的意义评价是否有事实支撑；保留有来源的评价，不批量删词。",
    "english_repeated_scaffolding": "复核重复的预告或收尾是否提供新信息；保留有意强调和真实结论。",
    "english_qualifier_stack": "核对多个限定是否各自改变含义；保留真实不确定性、适用范围和安全限制。",
}


def _pattern(value: str) -> re.Pattern[str]:
    return re.compile(value, re.IGNORECASE | re.MULTILINE | re.ASCII)


# These are small local candidate rules, not a port of an upstream watch list.
# Capture only the phrase, retaining its original Unicode offsets for the caller.
WRAPPERS = (
    _pattern(r"(?P<phrase>\bI (?:hope|trust) this (?:helps|is helpful)\b)"),
    _pattern(r"(?P<phrase>\blet me know if you(?:'|’)d like (?:me to|more)\b)"),
    _pattern(r"(?:^|(?<=[.!?]))[ \t]*(?P<phrase>Great question[!.])"),
    _pattern(r"(?P<phrase>\b(?:here is|here(?:'|’)s) (?:the|your) (?:generated|rewritten|requested) (?:text|article|draft)\b)"),
)

SIGNIFICANCE = (
    _pattern(r"(?P<phrase>\b(?:a|the) (?:pivotal|defining|transformative) (?:moment|milestone)\b)"),
    _pattern(r"(?P<phrase>\b(?:an?|the) (?:enduring|powerful|remarkable) testament to\b)"),
    _pattern(r"(?P<phrase>\b(?:ushers?|ushered|ushering) in (?:a|an) (?:new|unprecedented) era\b)"),
    _pattern(r"(?P<phrase>\b(?:lays?|laying|laid) (?:a|the) (?:solid|firm) foundation\b)"),
)

SCAFFOLDING = (
    _pattern(r"^[ \t]*(?P<phrase>Let(?:'|’)s (?:dive into|take a closer look at|explore)\b)"),
    _pattern(r"^[ \t]*(?P<phrase>Here(?:'|’)s (?:what you need to know|the thing)\b)"),
    _pattern(r"^[ \t]*(?P<phrase>Without further ado\b)"),
    _pattern(r"^[ \t]*(?P<phrase>(?:Let that sink in|That distinction matters|That(?:'|’)s the real (?:win|difference)|The takeaway is clear)[.!]?)[ \t]*$"),
)

QUALIFIERS = (
    _pattern(r"(?P<phrase>\b(?:could|might|may)[ \t]+(?:(?:potentially|possibly|perhaps|arguably)[ \t]+){2,}(?:be[ \t]+)?(?:argued|considered|seen|have|lead|suggest|affect|improve|change)\b)"),
    _pattern(r"(?P<phrase>\bit[ \t]+(?:could|might|may)[ \t]+(?:perhaps|potentially|possibly)[ \t]+be[ \t]+(?:argued|suggested)\b)"),
)


def observe(
    text: str, *, protected: tuple[tuple[int, int], ...], scene: str,
) -> list[tuple[str, int, int]]:
    """Return candidates for a caller-validated view and merged protection ranges.

    The caller owns input/output budgets, scene validation, original text and
    position rendering. No files, subprocesses, mutable state or network access.
    """
    starts = [start for start, _end in protected]

    def eligible(start: int, end: int) -> bool:
        index = bisect_right(starts, end - 1) - 1
        return index < 0 or protected[index][1] <= start

    def occurrences(patterns):
        return sorted({(tag, *match.span("phrase"))
                       for tag, pattern in enumerate(patterns) for match in pattern.finditer(text)
                       if eligible(*match.span("phrase"))}, key=lambda item: (item[1], item[2], item[0]))

    found = []

    def add(code, items):
        found.extend((code, start, end) for _tag, start, end in items)

    # A real assistant's report may legitimately offer context or describe work.
    # These wrappers become observations only inside standalone/personal prose.
    if scene != "engineering":
        add("english_assistant_wrapper", occurrences(WRAPPERS))
        items = occurrences(SCAFFOLDING)
        minimum = 3 if scene == "personal" else 2
        if len(items) >= minimum:
            add("english_repeated_scaffolding", items)

    items = occurrences(SIGNIFICANCE)
    distinct, repeated = (3, 4) if scene == "personal" else (2, 3)
    if len({item[0] for item in items}) >= distinct or len(items) >= repeated:
        add("english_significance_cluster", items)
    add("english_qualifier_stack", occurrences(QUALIFIERS))
    return found
