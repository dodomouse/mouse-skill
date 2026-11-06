"""Chinese prose observations and Markdown protection adapted from mouse-writer.

Source: src/mouse_writer/workbench_v2/checkers.py
Revision: 5645bc81e5abe27fe55088bfcda9081f6f4ec72d
Adaptation: omit the refusal pattern; safety/authorization explanations are not
style errors. These patterns observe phrasing, never infer human/AI authorship.
No runtime dependency on the source application.
"""
from __future__ import annotations

import re

_ASSISTANT_RESIDUE_PATTERNS = tuple(
    re.compile(pattern, flags=re.IGNORECASE)
    for pattern in (
        r"(?:作为(?:一名|一个)?(?:AI|人工智能)(?:语言)?模型[，,]?\s*我|我(?:是|作为)(?:一名|一个)?(?:AI|人工智能)(?:语言)?模型)",
        r"(?:如果|若)你愿意[，,]\s*我(?:还)?可以(?:继续|再)?(?:帮你|为你)?(?:补充|整理|改写|展开|生成)",
        r"(?:以下|下面)(?:内容)?是(?:我)?(?:根据|按照)你的(?:要求|需求)(?:为你)?(?:生成|整理|撰写)(?:的)?",
    )
)


_INFLATED_PROMOTIONAL_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?:具有|具备)(?:(?:十分|非常|极其)(?:的)?)?(?:重要|重大|深远|里程碑式)(?:的)?意义",
        r"(?:发挥|扮演)(?:着)?(?:至关重要|举足轻重|不可替代)(?:的)?(?:作用|角色)",
        r"(?:开启|开创|引领)(?:了)?[^。！？；;\n]{0,10}(?:全新|崭新)(?:的)?(?:时代|纪元|篇章)",
        r"为[^。！？；;\n]{1,16}(?:奠定|打下)(?:了)?(?:坚实|牢固)(?:的)?基础",
        r"(?:彰显|凸显|充分体现)(?:了)?[^。！？；;\n]{1,16}(?:重要性|价值|实力|担当)",
        r"(?:产生|带来)(?:了)?(?:极其|十分|非常)?(?:深远|重大)(?:的)?影响",
    )
)


_FORMULAIC_STRUCTURE_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"首先[，,:：]",
        r"其次[，,:：]",
        r"再次[，,:：]",
        r"最后[，,:：]",
        r"(?:综上所述|总而言之|由此可见)[，,:：]?",
    )
)


_REPETITIVE_OPENING_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"值得注意的是[，,:：]?",
        r"需要指出的是[，,:：]?",
        r"不可忽视的是[，,:：]?",
        r"不难发现[，,:：]?",
        r"可以看出[，,:：]?",
        r"从这个角度看[，,:：]?",
        r"在这一背景下[，,:：]?",
        r"与此同时[，,:：]?",
        r"换言之[，,:：]?",
        r"更进一步(?:地)?说[，,:：]?",
    )
)


_REPETITIVE_RHYTHM_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?:不是|并非)[^。！？；;\n]{1,24}(?:而是|而在于)",
        r"不仅[^。！？；;\n]{1,24}(?:而且|还|更)",
    )
)


_TRANSLATIONESE_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"当谈到[^。！？；;\n]{1,20}时",
        r"这(?:就是|正是)(?:为什么|为何)",
        r"在一天结束(?:的)?(?:时候|时)",
        r"(?:从|在)字面意义上(?:来说|看)",
        r"以一种[^。！？；;\n]{1,10}的方式",
        r"有意义的是[，,:：]?",
        r"事实是[，,:：]",
        r"在某种程度上(?:来说|讲)",
    )
)


_PROTECTED_BLOCK_PATTERNS = (
    re.compile(
        r"<(?:code|pre)\b[^>]*>.*?</(?:code|pre)>",
        flags=re.DOTALL | re.IGNORECASE,
    ),
    re.compile(r"(?m)^(?: {4}|\t)[^\n]*(?:\n|$)"),
    re.compile(r"“[^”]*”"),
    re.compile(r"‘[^’]*’"),
    re.compile(r"「[^」]*」"),
    re.compile(r"『[^』]*』"),
    re.compile(r'"(?:\\.|[^"\\])*"', flags=re.DOTALL),
    re.compile(r"(?<!\w)'(?:\\.|[^'\\])*'(?!\w)", flags=re.DOTALL),
    re.compile(r"<(?:https?://|mailto:)[^>\n]+>", flags=re.IGNORECASE),
    re.compile(r"(?m)^[ \t]{0,3}\[[^]\n]+\]:[^\n]*(?:\n|$)"),
    re.compile(r"asset://[^\s)\]>'\"]+", flags=re.IGNORECASE),
)


_LEXICAL_FACT_NUMBER = (
    r"[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)"
    r"(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?"
)

# These are literal quantity bounds, not a semantic classifier. Retain a short
# adjoining qualifier/operator chain with the number so ">" cannot become
# ">=" and "at least" cannot silently become "at most" during a style edit.
_QUANTITY_PREFIX = re.compile(
    r"(?:(?:>=|<=|==|!=|[<>≥≤≠≈~=～]|"
    r"不超过|不少于|不低于|不高于|不大于|不小于|大约|约为|至少|至多|超过|不足|"
    r"大于|小于|多于|少于|高于|低于|最多|最少|将近|接近|大致|不到|不满|恰好|约|"
    r"\b(?:at least|at most|no more than|no less than|more than|less than|"
    r"fewer than|up to|approximately|about|over|under|nearly)\b"
    r")[ \t\u00a0]*){1,3}\Z",
    re.IGNORECASE,
)
_NUMERIC_ANCHOR_START = re.compile(_LEXICAL_FACT_NUMBER)
_QUANTITY_COMPARISON_SUFFIX = re.compile(r"[ \t\u00a0]*(?:>=|<=|==|!=|[<>≥≤≠≈~=～])")


_LEXICAL_FACT_ANCHOR_PATTERNS = (
    # Keep a bounded rate unit together: changing km/h to km/s changes the
    # quantity even when its number and numerator are unchanged. This covers
    # known distance, mass, volume, data and count units, not arbitrary formulas.
    re.compile(
        rf"(?<![A-Za-z0-9_]){_LEXICAL_FACT_NUMBER}[ \t\u00a0]*(?:"
        r"毫米|厘米|千米|公里|米|毫克|千克|公斤|克|吨|毫升|升|"
        r"千字节|兆字节|吉字节|字节|人次|人|次|个|"
        r"mm|cm|km|m|kg|mg|\u00b5g|ug|g|lb|oz|mL|\u00b5L|uL|L|[kKMGT]i?B|B"
        r")[ \t\u00a0]*/[ \t\u00a0]*(?:"
        r"纳秒|微秒|毫秒|秒|分钟|小时|天|"
        r"ns|us|\u00b5s|\u03bcs|ms|s|min|h"
        r")(?![A-Za-z0-9_])"
    ),
    re.compile(
        rf"(?<![A-Za-z0-9_]){_LEXICAL_FACT_NUMBER}[ \t\u00a0]*(?:"
        r"纳秒|微秒|毫秒|秒|分钟|小时|天|周|个月|年|"
        r"千赫兹|兆赫兹|吉赫兹|赫兹|千字节|兆字节|吉字节|字节|"
        r"毫米|厘米|千米|公里|平方米|立方米|米|"
        r"毫克|千克|公斤|克|吨|毫升|升|摄氏度|度|"
        r"亿元|万元|元|美元|欧元|次|个|项|条|人次|人|台|倍"
        r")(?![A-Za-z0-9_])"
    ),
    re.compile(
        r"(?<![A-Za-z0-9_])(?:"
        r"[12][0-9]{3}[-/.](?:0?[1-9]|1[0-2])[-/.]"
        r"(?:0?[1-9]|[12][0-9]|3[01])|"
        r"[12][0-9]{3}\u5e74(?:0?[1-9]|1[0-2])\u6708"
        r"(?:0?[1-9]|[12][0-9]|3[01])\u65e5"
        r")(?![A-Za-z0-9_])"
    ),
    re.compile(
        r"(?<![A-Za-z0-9_])(?:"
        r"[vV][0-9]+(?:\.[0-9]+){0,3}|"
        r"[0-9]+(?:\.[0-9]+){2,3}"
        r")(?:[-+][0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?"
        r"(?![A-Za-z0-9_])"
    ),
    re.compile(
        rf"(?<![A-Za-z0-9_]){_LEXICAL_FACT_NUMBER}[ \t\u00a0]*(?:"
        r"%|\u2030|\u00b0[CF]|"
        r"[kMGT]?(?:Hz|SPS|bps)|"
        r"(?:[kKMGT]i?B|B)(?:/s)?|"
        r"(?:ns|us|\u00b5s|\u03bcs|ms|s|min|h)|"
        r"(?:mV|V|mA|A|mW|W|kW)|"
        r"(?:kg|mg|\u00b5g|ug|g|lb|oz)|"
        r"(?:mL|\u00b5L|uL|L)|"
        r"(?:mm|cm|km|m|px|dpi)|"
        r"(?:dB|rpm)"
        r")(?![A-Za-z0-9_])"
    ),
    re.compile(
        rf"(?<![A-Za-z0-9_]){_LEXICAL_FACT_NUMBER}(?:%|\u2030)?"
        r"(?![A-Za-z0-9_])"
    ),
)


_ASCII_IDENTIFIER_CANDIDATE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"[A-Za-z0-9]+(?:[._/-][A-Za-z0-9]+)*"
    r"(?![A-Za-z0-9_])"
)


_ASCII_ACRONYM_PREFIX_PASCAL_CASE_PATTERN = re.compile(
    r"[A-Z]{2,}[A-Z][a-z]+(?:[A-Z][a-z]+)*"
)


_ASCII_ALL_CAPS_EXPRESSIVE_STOPLIST = frozenset({"THIS"})


_LINE_END_PATTERN = re.compile(r"\r\n?|\n")


_SENTENCE_PATTERN = re.compile(r"[^。.!！？?；;\n]+(?:[。.!！？?；;]+|$)")


def _pattern_spans(
    text: str,
    patterns: tuple[re.Pattern[str], ...],
) -> tuple[tuple[int, int], ...]:
    spans = {
        match.span()
        for pattern in patterns
        for match in pattern.finditer(text)
        if match.end() > match.start()
    }
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _ranges_overlap(
    first_start: int,
    first_end: int,
    second_start: int,
    second_end: int,
) -> bool:
    return first_start < second_end and second_start < first_end


def _ascii_identifier_is_high_confidence(value: str) -> bool:
    if not any(character.isalpha() for character in value):
        return False
    if any("0" <= character <= "9" for character in value):
        return True
    if re.search(r"[a-z][A-Z]", value) is not None:
        return True
    if _ASCII_ACRONYM_PREFIX_PASCAL_CASE_PATTERN.fullmatch(value) is not None:
        return True
    if len(value) >= 3 and value.isascii() and value.isalpha() and value.isupper():
        return value not in _ASCII_ALL_CAPS_EXPRESSIVE_STOPLIST
    segments = re.split(r"[._/-]", value)
    if len(segments) == 1:
        return False
    return any(
        2 <= len(segment) <= 8
        and segment.isascii()
        and segment.isalpha()
        and segment.isupper()
        for segment in segments
    )


def _lexical_fact_anchor_ranges(text: str) -> tuple[tuple[int, int], ...]:
    candidates: set[tuple[int, int]] = set()
    for pattern in _LEXICAL_FACT_ANCHOR_PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span()
            if _NUMERIC_ANCHOR_START.match(text, start, end):
                # Bounded lookbehind keeps repeated numeric anchors linear in
                # input size and preserves original Unicode character offsets.
                window = max(0, start - 64)
                prefix = _QUANTITY_PREFIX.search(text[window:start])
                if prefix is not None:
                    start = window + prefix.start()
                suffix = _QUANTITY_COMPARISON_SUFFIX.match(text, end)
                if suffix is not None:
                    end = suffix.end()
            candidates.add((start, end))
    candidates.update(
        match.span()
        for match in _ASCII_IDENTIFIER_CANDIDATE_PATTERN.finditer(text)
        if _ascii_identifier_is_high_confidence(match.group(0))
    )
    selected: list[tuple[int, int]] = []
    for start, end in sorted(candidates):
        if selected and start < selected[-1][1]:
            # Two quantities may share the same comparison operator, as in
            # "10 < 20". Keep their union rather than discarding one number.
            selected[-1] = (selected[-1][0], max(selected[-1][1], end))
        else:
            selected.append((start, end))
    return tuple(selected)


def _protected_prose_ranges(
    text: str,
    *,
    reference_labels: frozenset[str] = frozenset(),
) -> tuple[tuple[int, int], ...]:
    spans = set(_pattern_spans(text, _PROTECTED_BLOCK_PATTERNS))
    spans.update(_closed_frontmatter_ranges(text))
    spans.update(_closed_fenced_code_ranges(text))
    spans.update(_inline_code_ranges(text))
    spans.update(
        _inline_markdown_link_ranges(
            text,
            reference_labels=reference_labels,
        )
    )
    spans.update(_lazy_blockquote_ranges(text))
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _closed_frontmatter_ranges(text: str) -> tuple[tuple[int, int], ...]:
    """Protect a closed, leading metadata mapping without parsing YAML.

    A plain horizontal rule followed by prose is not metadata. Require the
    root content to resemble a metadata mapping, or an empty block. Reject
    unindented prose anywhere in the block; scalar-only YAML is deliberately
    not inferred from ambiguous prose.
    """
    opener = re.match(r"\A\ufeff?---[ \t]*(?:\r\n|\r|\n)", text)
    if opener is None:
        return ()
    closer = re.search(r"(?<![^\r\n])(?:---|\.\.\.)[ \t]*(?:\r\n|\r|\n|$)",
                       text[opener.end():])
    if closer is None:
        return ()
    boundary = opener.end() + closer.start()
    key = re.compile(r'''^(?:"(?:\\.|[^"\\])*"|'(?:''|[^'])*'|[^\s#'"][^:]*):(?:[ \t]|$)''')
    mapping_seen = False
    allow_root_sequence = False
    for line in text[opener.end():boundary].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            if not mapping_seen:
                return ()
            continue
        # YAML allows an unindented sequence as the value of an empty key.
        # Requiring that key avoids interpreting an ordinary prose list as
        # metadata merely because the document starts with a horizontal rule.
        if re.match(r"^-(?:[ \t]|$)", line):
            if not allow_root_sequence:
                return ()
            continue
        match = key.match(line)
        if match is None:
            return ()
        mapping_seen = True
        value = line[match.end():].strip()
        allow_root_sequence = not value or value.startswith("#")
    return ((0, opener.end() + closer.end()),)


def _markdown_character_is_escaped(text: str, index: int) -> bool:
    backslashes = 0
    cursor = index - 1
    while cursor >= 0 and text[cursor] == "\\":
        backslashes += 1
        cursor -= 1
    return backslashes % 2 == 1


def _inline_code_ranges(text: str) -> tuple[tuple[int, int], ...]:
    runs = tuple(
        match
        for match in re.finditer(r"`+", text)
        if not _markdown_character_is_escaped(text, match.start())
    )
    ranges: list[tuple[int, int]] = []
    index = 0
    while index < len(runs):
        opener = runs[index]
        width = opener.end() - opener.start()
        closer_index = next(
            (
                candidate_index
                for candidate_index in range(index + 1, len(runs))
                if runs[candidate_index].end() - runs[candidate_index].start() == width
            ),
            None,
        )
        if closer_index is None:
            index += 1
            continue
        closer = runs[closer_index]
        ranges.append((opener.start(), closer.end()))
        index = closer_index + 1
    return tuple(ranges)


def _balanced_markdown_end(
    text: str,
    start: int,
    opener: str,
    closer: str,
) -> int | None:
    depth = 0
    index = start
    while index < len(text):
        character = text[index]
        if character == "\\":
            index += 2
            continue
        if character == "\n":
            return None
        if character == opener:
            depth += 1
        elif character == closer:
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return None


def _markdown_reference_label(value: str) -> str:
    return " ".join(value.casefold().split())


def _markdown_reference_definitions(text: str) -> frozenset[str]:
    return frozenset(
        _markdown_reference_label(match.group("label"))
        for match in re.finditer(
            r"(?m)^[ \t]{0,3}\[(?P<label>[^]\n]+)\]:[^\n]*(?:\n|$)",
            text,
        )
    )


def _inline_markdown_link_ranges(
    text: str,
    *,
    reference_labels: frozenset[str] = frozenset(),
) -> tuple[tuple[int, int], ...]:
    definitions = set(reference_labels)
    definitions.update(_markdown_reference_definitions(text))
    ranges: list[tuple[int, int]] = []
    index = 0
    while index < len(text):
        marker_start = index
        if text.startswith("![", index):
            label_start = index + 1
        elif text[index] == "[":
            label_start = index
        else:
            index += 1
            continue
        label_end = _balanced_markdown_end(text, label_start, "[", "]")
        if label_end is None:
            index = label_start + 1
            continue
        if text.startswith("(", label_end):
            destination_end = _balanced_markdown_end(text, label_end, "(", ")")
        elif text.startswith("[", label_end):
            destination_end = _balanced_markdown_end(text, label_end, "[", "]")
        else:
            label = text[label_start + 1 : label_end - 1]
            destination_end = (
                label_end if _markdown_reference_label(label) in definitions else None
            )
        if destination_end is None:
            index = label_end
            continue
        ranges.append((marker_start, destination_end))
        index = destination_end
    return tuple(ranges)


_BLOCKQUOTE_INTERRUPTER = re.compile(
    r"^[ \t]{0,3}(?:"
    r"#{1,6}(?:[ \t]+|$)|"
    r"(?:[-+*]|\d+[.)])[ \t]+|"
    r"`{3,}|~{3,}|"
    r"(?:-{3,}|\*{3,}|_{3,})[ \t]*$"
    r")"
)


def _lazy_blockquote_ranges(text: str) -> tuple[tuple[int, int], ...]:
    lines = tuple(re.finditer(r"[^\n]*(?:\n|$)", text))
    ranges: list[tuple[int, int]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not re.match(r"^[ \t]*>", line.group(0)):
            index += 1
            continue
        start = line.start()
        end = line.end()
        index += 1
        while index < len(lines):
            continuation = lines[index]
            raw = continuation.group(0)
            if not raw.strip() or _BLOCKQUOTE_INTERRUPTER.match(raw.rstrip("\r\n")):
                break
            end = continuation.end()
            index += 1
        ranges.append((start, end))
    return tuple(ranges)


def _closed_fenced_code_ranges(
    text: str, *, unclosed: list[int] | None = None,
) -> tuple[tuple[int, int], ...]:
    """Return only closed CommonMark-style fenced code blocks.

    A fence may be indented by up to three spaces, uses at least three matching
    backticks or tildes, and closes with a fence of the same character whose
    length is at least the opener length.  Unclosed fences are deliberately not
    protected because treating them as code through EOF would hide later prose.
    """

    def line_at(start: int) -> tuple[str, int]:
        line_end = _LINE_END_PATTERN.search(text, start)
        if line_end is None:
            return text[start:], len(text)
        return text[start : line_end.start()], line_end.end()

    def opening_fence(line: str) -> tuple[str, int] | None:
        indent = len(line) - len(line.lstrip(" "))
        if indent > 3:
            return None
        body = line[indent:]
        if not body or body[0] not in "`~":
            return None
        marker = body[0]
        length = len(body) - len(body.lstrip(marker))
        if length < 3:
            return None
        info = body[length:]
        if marker == "`" and "`" in info:
            return None
        return marker, length

    def is_closing_fence(line: str, marker: str, minimum: int) -> bool:
        indent = len(line) - len(line.lstrip(" "))
        if indent > 3:
            return False
        body = line[indent:]
        length = len(body) - len(body.lstrip(marker))
        return length >= minimum and not body[length:].strip(" \t")

    protected: list[tuple[int, int]] = []
    open_start: int | None = None
    open_marker = ""
    open_minimum = 0
    cursor = 0
    while cursor < len(text):
        line, next_cursor = line_at(cursor)
        if open_start is None:
            opener = opening_fence(line)
            if opener is not None:
                open_start = cursor
                open_marker, open_minimum = opener
            cursor = next_cursor
            continue
        if is_closing_fence(line, open_marker, open_minimum):
            protected.append((open_start, next_cursor))
            open_start = None
            open_marker = ""
            open_minimum = 0
        cursor = next_cursor
    if open_start is not None and unclosed is not None:
        unclosed.append(open_start)
    return tuple(protected)


def _naturalness_thresholds(
    form_id: str,
    channel: str,
) -> tuple[int, int, int, int]:
    personal_scene = form_id.casefold().startswith(
        "personal."
    ) or channel.casefold() in {
        "diary",
        "journal",
        "personal",
        "personal-blog",
    }
    if personal_scene:
        return 3, 4, 4, 4
    return 2, 3, 3, 3


def _span_is_protected(
    start: int,
    end: int,
    protected: tuple[tuple[int, int], ...],
) -> bool:
    return any(
        start < protected_end and end > protected_start
        for protected_start, protected_end in protected
    )


def _unprotected_tagged_pattern_spans(
    text: str,
    patterns: tuple[re.Pattern[str], ...],
    protected: tuple[tuple[int, int], ...],
) -> tuple[tuple[int, int, int], ...]:
    spans = {
        (tag, match.start(), match.end())
        for tag, pattern in enumerate(patterns)
        for match in pattern.finditer(text)
        if match.end() > match.start()
        and not _span_is_protected(match.start(), match.end(), protected)
    }
    return tuple(sorted(spans, key=lambda item: (item[1], item[2], item[0])))


def _sentence_opening_spans(
    text: str,
    patterns: tuple[re.Pattern[str], ...],
    protected: tuple[tuple[int, int], ...],
) -> tuple[tuple[int, int, int], ...]:
    spans: list[tuple[int, int, int]] = []
    for sentence in _SENTENCE_PATTERN.finditer(text):
        raw = sentence.group(0)
        leading = len(raw) - len(raw.lstrip())
        content_start = sentence.start() + leading
        for tag, pattern in enumerate(patterns):
            match = pattern.match(text, content_start, sentence.end())
            if match is None or _span_is_protected(
                match.start(), match.end(), protected
            ):
                continue
            spans.append((tag, match.start(), match.end()))
    return tuple(spans)
