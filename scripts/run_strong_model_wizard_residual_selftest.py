#!/usr/bin/env python3
"""Reject retired external-method execution support in the strong-model Wizard.

The repository is scanned through ``git ls-files`` and Python file reads.  This
is intentional: on protected Windows workspaces, ripgrep can omit tracked files
whose bytes remain readable through the filesystem and Git.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SELF_PATH = "scripts/run_strong_model_wizard_residual_selftest.py"
ACTIVE_TASK_CONTEXT_SOURCE = (
    "wuyong-task-wizard/internal-modules/"
    "wuyong-task-context/scripts/tool.py"
)
RETIRED_PROVIDER_WORD = "super" + "powers"
REFERENCE_ONLY_PROVIDER = "matt" + "pocock/skills"
REFERENCE_ONLY_AUDIT = "upstream-audits/" + "matt" + "pocock-skills.md"
OFFICIAL_REPOSITORY_URL = "https://github.com/obra/" + RETIRED_PROVIDER_WORD
LEGACY_V2_SCHEMA = "wuyong-project-task-context/v2"
LEGACY_CONTROL_BEGIN = "<!-- wuyong-task-context:json:begin -->"
LEGACY_CONTROL_END = "<!-- wuyong-task-context:json:end -->"
LEGACY_TASK_SNAPSHOT = re.compile(
    r"^codex_context/tasks/([A-Za-z0-9][A-Za-z0-9._-]{0,79})/current-context\.md$"
)
LEGACY_V2_ENVELOPE_FIELDS = {
    "implementation_root",
    "implementation_root_identity",
    "revision",
    "saved_at",
    "schema_version",
    "snapshot",
    "snapshot_sha256",
    "task_id",
}
RETIRED_PROVIDER_INVENTORY_PATH = (
    "test/test_" + RETIRED_PROVIDER_WORD + "_route_contract.py"
)

FORBIDDEN_LITERALS = (
    "TRUSTED_" + "SUPER" + "POWERS",
    RETIRED_PROVIDER_WORD + "@openai-curated",
    RETIRED_PROVIDER_WORD + "_default_enabled",
    RETIRED_PROVIDER_WORD + "_enabled",
    RETIRED_PROVIDER_WORD + "_required",
    "Method" + "Invocation",
    "--with-" + RETIRED_PROVIDER_WORD,
    "--check-" + RETIRED_PROVIDER_WORD,
    "--plan-" + RETIRED_PROVIDER_WORD + "-install",
    "-With" + "Super" + "powers",
    "brain" + "storming",
    "writing-" + "plans",
    "executing-" + "plans",
    "using-" + RETIRED_PROVIDER_WORD,
    "receiving-" + "code-review",
    "writing-" + "skills",
)

RETIRED_PATHS = (
    "scripts/wuyong_method_route_bridge.py",
    "wuyong-optimize-test",
    "wuyong-task-wizard/internal-modules/wuyong-diagnose-loop",
    "wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline",
    "wuyong-task-wizard/internal-modules/wuyong-tdd-slice",
    "wuyong-task-wizard/internal-modules/wuyong-change-impact-reviewer",
    "wuyong-task-wizard/internal-modules/wuyong-verification-orchestrator",
    "wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter",
    "wuyong-task-wizard/schemas/wuyong-method-invocation.schema.json",
    "test/test_external_method_adapter.py",
    f"test/test_{RETIRED_PROVIDER_WORD}_route_contract.py",
    f"test/test_{RETIRED_PROVIDER_WORD}_bridge_contract.py",
    f"docs/{RETIRED_PROVIDER_WORD}",
)
DECISION_GATE_REQUIRED_PATHS = (
    "wuyong-task-wizard/internal-runtime/decision-gate/README.md",
    "wuyong-task-wizard/internal-runtime/decision-gate/decision-request.schema.json",
    "wuyong-task-wizard/internal-runtime/decision-gate/decision-session.schema.json",
    "wuyong-task-wizard/internal-runtime/decision-gate/decision_gate.py",
    "wuyong-task-wizard/internal-runtime/decision-gate/selftest.py",
)

READONLY_SOURCE_PREFIX = "wuyong-check-version/"
READONLY_SOURCE_TEST = "test/test_skill_function_contracts.py"
EXTERNAL_SOURCE_DOC = "EXTERNAL_SKILLS.md"
OFFICIAL_AUDIT_DOC = "upstream-audits/wuyong-external-method-providers.md"
HISTORICAL_RELEASE_NOTE = re.compile(
    r"^RELEASE_NOTES_[A-Za-z0-9._-]+\.md$", re.IGNORECASE
)
PLAIN_RETIRED_PROVIDER = re.compile(re.escape(RETIRED_PROVIDER_WORD), re.IGNORECASE)
AUDIT_SOURCE_SEMANTICS = re.compile(
    r"GitHub\s+official\s+source|official\s+(?:repository|source)|"
    r"官方仓库|官方来源|只读|read[ -]?only|no-vendor",
    re.IGNORECASE,
)
AUDIT_RUNTIME_SEMANTICS = re.compile(
    r"\binstall(?:er|ation|ed|ing)?\b|\bdetect(?:ion|ed|ing)?\b|"
    r"\bcall(?:ed|ing|able|ability)?\b|\binvok(?:e|ed|ing|ation)\b|"
    r"\btrust(?:ed|ing|worthiness)?\b|\badapter\b|\bfallback\b|"
    r"安装|检测|探测|调用|信任|校验|适配|回退|降级",
    re.IGNORECASE,
)
ACTIVE_METHOD_PROVIDER_PATTERNS = (
    re.compile(
        r"外部方法\s*provider|external[ \t]+method[ \t]+providers?|"
        r"\bmethod[ \t]+providers?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bprovider\b.{0,12}(?:按需|可选|显式).{0,12}(?:启用|加载|选择|调用)|"
        r"(?:enable|load|select|invoke).{0,24}\bmethod[\s-]+provider\b",
        re.IGNORECASE,
    ),
)
LEGACY_CONTEXT = re.compile(
    r"\blegacy(?:_[a-z0-9]+)*\b|旧(?:输入|请求)|兼容输入",
    re.IGNORECASE,
)
NORMALIZATION_CONTRACT_MARKERS = (
    "legacy_request",
    "wizard-strict-execution",
    "external_provider_called",
)
ACTIVE_TASK_CONTEXT_FORBIDDEN = (
    ("habit concurrency import", re.compile(r"\bhabit_concurrency\b")),
    ("habit planner call", re.compile(r"\b(?:habit_policy|normalize_habit_mode)\b")),
    ("fixed agent floor", re.compile(r"\b(?:next_)?agent_floor\b")),
    (
        "fixed lite two-agent target",
        re.compile(r"(?i)[\"']?(?:wuyong-habit-)?lite[\"']?\s*:\s*2\b"),
    ),
    (
        "fixed full four-agent target",
        re.compile(r"(?i)[\"']?(?:wuyong-habit-)?full[\"']?\s*:\s*4\b"),
    ),
    (
        "fixed ultra eight-agent target",
        re.compile(r"(?i)[\"']?(?:wuyong-habit-)?ultra[\"']?\s*:\s*8\b"),
    ),
    ("full-load planner", re.compile(r"(?i)\bfull[-_]load\b")),
    ("forced respawn action", re.compile(r"\brespawn-required\b")),
)


@dataclass(frozen=True)
class Violation:
    path: str
    rule: str
    line: int | None = None
    excerpt: str = ""

    def render(self) -> str:
        location = self.path if self.line is None else f"{self.path}:{self.line}"
        suffix = f": {self.excerpt}" if self.excerpt else ""
        return f"{location}: {self.rule}{suffix}"


def _git_files(root: Path) -> list[str]:
    result = subprocess.run(
        [
            "git",
            "-C",
            os.fspath(root),
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "-z",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git ls-files failed ({result.returncode}): {detail}")
    paths = {
        item.decode("utf-8", errors="surrogateescape").replace("\\", "/")
        for item in result.stdout.split(b"\0")
        if item
    }
    return sorted(paths)


def _read_source(path: Path) -> str | None:
    if path.is_symlink():
        return os.readlink(path)
    if not path.is_file():
        return None
    payload = path.read_bytes()
    if b"\0" in payload[:8192]:
        return None
    if payload.startswith((b"\xff\xfe", b"\xfe\xff")):
        return payload.decode("utf-16", errors="replace")
    return payload.decode("utf-8-sig", errors="replace")


def _is_historical_release_note(relative: str) -> bool:
    return "/" not in relative and bool(HISTORICAL_RELEASE_NOTE.fullmatch(relative))


def _legacy_normalization_context(lines: list[str], index: int) -> bool:
    document = "\n".join(lines).casefold()
    if not all(marker in document for marker in NORMALIZATION_CONTRACT_MARKERS):
        return False
    start = max(0, index - 6)
    end = min(len(lines), index + 7)
    window = "\n".join(lines[start:end])
    return bool(LEGACY_CONTEXT.search(window))


def _readonly_official_source_line_allowed(relative: str, line: str) -> bool:
    if relative not in {EXTERNAL_SOURCE_DOC, OFFICIAL_AUDIT_DOC}:
        return False
    return (
        OFFICIAL_REPOSITORY_URL in line
        and bool(AUDIT_SOURCE_SEMANTICS.search(line))
        and not AUDIT_RUNTIME_SEMANTICS.search(line)
    )


def _canonical_json(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _count_exact_json_value(value: object, expected: str) -> int:
    if isinstance(value, dict):
        return sum(_count_exact_json_value(item, expected) for item in value.values())
    if isinstance(value, list):
        return sum(_count_exact_json_value(item, expected) for item in value)
    return int(value == expected)


def _strict_json_loads(value: str) -> object:
    def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, item in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = item
        return result

    def reject_non_finite(token: str) -> object:
        raise ValueError(f"non-finite JSON number: {token}")

    return json.loads(
        value,
        object_pairs_hook=reject_duplicate_keys,
        parse_constant=reject_non_finite,
    )


def _legacy_v2_inventory_allowed_lines(relative: str, text: str) -> set[int]:
    """Allow only digest-bound retired paths in three legacy inventory fields."""

    match = LEGACY_TASK_SNAPSHOT.fullmatch(relative)
    if match is None:
        return set()
    lines = text.splitlines()
    if (
        lines.count(LEGACY_CONTROL_BEGIN) != 1
        or lines.count(LEGACY_CONTROL_END) != 1
    ):
        return set()
    begin = lines.index(LEGACY_CONTROL_BEGIN)
    end = lines.index(LEGACY_CONTROL_END)
    if (
        end <= begin + 3
        or lines[begin + 1] != "```json"
        or lines[end - 1] != "```"
    ):
        return set()
    control_text = "\n".join(lines[begin + 2 : end - 1])
    try:
        envelope = _strict_json_loads(control_text)
    except (json.JSONDecodeError, UnicodeError, ValueError):
        return set()
    task_id = match.group(1)
    if (
        not isinstance(envelope, dict)
        or set(envelope) != LEGACY_V2_ENVELOPE_FIELDS
        or envelope.get("schema_version") != LEGACY_V2_SCHEMA
        or envelope.get("task_id") != task_id
        or isinstance(envelope.get("revision"), bool)
        or not isinstance(envelope.get("revision"), int)
        or envelope["revision"] < 1
        or not isinstance(envelope.get("implementation_root"), str)
        or not str(envelope["implementation_root"]).startswith("/")
        or not isinstance(envelope.get("implementation_root_identity"), str)
        or not re.fullmatch(
            r"[0-9a-f]{64}",
            str(envelope["implementation_root_identity"]),
        )
        or json.dumps(
            envelope,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        != control_text
    ):
        return set()
    snapshot = envelope.get("snapshot")
    stored_digest = envelope.get("snapshot_sha256")
    if (
        not isinstance(snapshot, dict)
        or snapshot.get("task_id") != task_id
        or not isinstance(stored_digest, str)
        or not re.fullmatch(r"[0-9a-f]{64}", stored_digest)
        or hashlib.sha256(_canonical_json(snapshot).encode("utf-8")).hexdigest()
        != stored_digest
    ):
        return set()
    if (
        text.count(f"- 快照修订号：`{envelope['revision']}`") != 1
        or text.count(f"- Snapshot SHA-256：`{stored_digest}`") != 1
    ):
        return set()

    changed_files = snapshot.get("changed_files")
    workspace_state = snapshot.get("workspace_state")
    if not isinstance(changed_files, list) or not isinstance(workspace_state, dict):
        return set()
    allowed_count = sum(
        1
        for item in changed_files
        if isinstance(item, dict)
        and item.get("path") == RETIRED_PROVIDER_INVENTORY_PATH
    )
    for field in ("generated_unreviewed", "unrelated_dirty_changes"):
        values = workspace_state.get(field)
        if not isinstance(values, list):
            return set()
        allowed_count += sum(
            1 for value in values if value == RETIRED_PROVIDER_INVENTORY_PATH
        )
    if (
        allowed_count == 0
        or _count_exact_json_value(snapshot, RETIRED_PROVIDER_INVENTORY_PATH)
        != allowed_count
    ):
        return set()

    encoded = json.dumps(RETIRED_PROVIDER_INVENTORY_PATH, ensure_ascii=False)
    allowed_renderings = {
        encoded,
        encoded + ",",
        f'"path": {encoded}',
        f'"path": {encoded},',
    }
    allowed_lines = {
        line_number
        for line_number in range(begin + 3, end)
        if lines[line_number - 1].strip() in allowed_renderings
    }
    if len(allowed_lines) != allowed_count:
        return set()
    return allowed_lines


def _plain_retired_provider_allowed(
    relative: str,
    lines: list[str],
    index: int,
) -> bool:
    if _is_historical_release_note(relative):
        return True
    if relative.startswith(READONLY_SOURCE_PREFIX):
        return True
    if relative == READONLY_SOURCE_TEST:
        start = max(0, index - 2)
        end = min(len(lines), index + 3)
        test_window = "\n".join(lines[start:end]).casefold()
        return "wuyong-check-version" in test_window or "check_versions" in test_window
    if _legacy_normalization_context(lines, index):
        return True
    if relative == EXTERNAL_SOURCE_DOC:
        line = lines[index]
        return (
            _readonly_official_source_line_allowed(relative, line)
            or line.strip().casefold()
            in {
                f"### {RETIRED_PROVIDER_WORD}",
                f"## {RETIRED_PROVIDER_WORD}",
            }
            or "支持已移除" in line
            or "support removed" in line.casefold()
        )
    if relative == OFFICIAL_AUDIT_DOC:
        return _readonly_official_source_line_allowed(relative, lines[index])
    return False


def _forbidden_path_rule(relative: str) -> str | None:
    folded = relative.casefold()
    if RETIRED_PROVIDER_WORD in folded:
        return "retired external-method provider path or filename"
    if "wuyong-external-capability-adapter" in folded:
        return "retired external capability adapter path"
    if "wuyong-method-invocation" in folded:
        return "retired method-invocation schema/path"
    return None


def _scan_text(relative: str, text: str) -> list[Violation]:
    if relative == SELF_PATH or _is_historical_release_note(relative):
        return []
    violations: list[Violation] = []
    lines = text.splitlines()
    legacy_inventory_allowed_lines = _legacy_v2_inventory_allowed_lines(
        relative,
        text,
    )
    folded_literals = tuple((literal, literal.casefold()) for literal in FORBIDDEN_LITERALS)
    for index, line in enumerate(lines):
        folded = line.casefold()
        if (
            REFERENCE_ONLY_PROVIDER in folded
            and relative != REFERENCE_ONLY_AUDIT
        ):
            violations.append(
                Violation(
                    relative,
                    "reference-only external skill source leaked outside its audit record",
                    index + 1,
                    line.strip()[:180],
                )
            )
        matched_literal = False
        for literal, needle in folded_literals:
            if needle in folded:
                violations.append(
                    Violation(
                        relative,
                        f"forbidden execution-support token {literal!r}",
                        index + 1,
                        line.strip()[:180],
                    )
                )
                matched_literal = True
        if (
            PLAIN_RETIRED_PROVIDER.search(line)
            and not matched_literal
            and index + 1 not in legacy_inventory_allowed_lines
            and not _plain_retired_provider_allowed(relative, lines, index)
        ):
            violations.append(
                Violation(
                    relative,
                    "plain retired-provider reference outside controlled legacy/source allowlist",
                    index + 1,
                    line.strip()[:180],
                )
            )
        if not _readonly_official_source_line_allowed(relative, line):
            for pattern in ACTIVE_METHOD_PROVIDER_PATTERNS:
                if pattern.search(line):
                    violations.append(
                        Violation(
                            relative,
                            "active external-method provider methodology is retired",
                            index + 1,
                            line.strip()[:180],
                        )
                    )
                    break
    return violations


def _scan_active_task_context(relative: str, text: str) -> list[Violation]:
    if relative != ACTIVE_TASK_CONTEXT_SOURCE:
        return []
    violations: list[Violation] = []
    for rule, pattern in ACTIVE_TASK_CONTEXT_FORBIDDEN:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            excerpt = text.splitlines()[line - 1].strip()[:180]
            violations.append(Violation(relative, rule, line, excerpt))
    return violations


def _required_absence_violations(root: Path) -> list[Violation]:
    violations: list[Violation] = []
    for relative in RETIRED_PATHS:
        if (root / relative).exists():
            violations.append(Violation(relative, "retired path must not exist"))
    for relative in DECISION_GATE_REQUIRED_PATHS:
        if not (root / relative).is_file():
            violations.append(
                Violation(relative, "required internal Decision Gate file is missing")
            )
    return violations


def scan_repository(root: Path) -> tuple[list[Violation], int]:
    violations = _required_absence_violations(root)
    files = _git_files(root)
    inspected = 0
    for relative in files:
        candidate = root / relative
        if not candidate.exists() and not candidate.is_symlink():
            continue
        path_rule = _forbidden_path_rule(relative)
        if path_rule:
            violations.append(Violation(relative, path_rule))
        text = _read_source(candidate)
        if text is None:
            continue
        inspected += 1
        violations.extend(_scan_text(relative, text))
        violations.extend(_scan_active_task_context(relative, text))
    unique = {
        (item.path, item.line, item.rule, item.excerpt): item for item in violations
    }
    ordered = sorted(
        unique.values(),
        key=lambda item: (item.path.casefold(), item.line or 0, item.rule),
    )
    return ordered, inspected


def _assert_fixture(
    name: str,
    relative: str,
    text: str,
    *,
    should_fail: bool,
) -> list[str]:
    failed = bool(_scan_text(relative, text))
    if failed == should_fail:
        return []
    expectation = "rejected" if should_fail else "allowed"
    return [f"{name}: expected fixture to be {expectation}"]


def run_internal_selftest(root: Path) -> int:
    problems: list[str] = []
    problems.extend(
        _assert_fixture(
            "reference-only provider in executable source",
            "scripts/example.py",
            f'provider = "{REFERENCE_ONLY_PROVIDER}"\n',
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "reference-only provider audit",
            REFERENCE_ONLY_AUDIT,
            f"# audit: {REFERENCE_ONLY_PROVIDER}\n",
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "provider flag",
            "scripts/example.py",
            f"{RETIRED_PROVIDER_WORD}_enabled = True\n",
            should_fail=True,
        )
    )
    active_runtime_fixtures = (
        ("task-context habit import", "from habit_concurrency import habit_policy\n"),
        ("task-context agent floor", "next_agent_floor = agent_floor\n"),
        (
            "task-context fixed targets",
            'targets = {"lite": 2, "full": 4, "ultra": 8}\n',
        ),
        ("task-context full-load planner", "mode = 'full-load'\n"),
    )
    for name, text in active_runtime_fixtures:
        if not _scan_active_task_context(ACTIVE_TASK_CONTEXT_SOURCE, text):
            problems.append(f"{name}: expected active source fixture to be rejected")
        if _scan_active_task_context("RELEASE_NOTES_V8.4.md", text):
            problems.append(f"{name}: historical/disconnected source must stay allowlisted")
    problems.extend(
        _assert_fixture(
            "renamed provider support",
            "scripts/example.py",
            f'provider_id = "{RETIRED_PROVIDER_WORD}"\n',
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "provider identifier",
            "scripts/example.py",
            f"def _detect_{RETIRED_PROVIDER_WORD}():\n    return True\n",
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "legacy normalization",
            "scripts/example.py",
            f"legacy_request: {RETIRED_PROVIDER_WORD}\n"
            "normalized_to: wizard-strict-execution\n"
            "external_provider_called: false\n",
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "legacy parser constants",
            "scripts/example.py",
            f'LEGACY_{RETIRED_PROVIDER_WORD.upper()}_TERMS = ("use {RETIRED_PROVIDER_WORD}",)\n'
            f'legacy_request = "{RETIRED_PROVIDER_WORD}"\n'
            'normalized_to = "wizard-strict-execution"\n'
            "external_provider_called = False\n",
            should_fail=False,
        )
    )
    legacy_relative = "codex_context/tasks/residual-fixture/current-context.md"
    legacy_snapshot = {
        "changed_files": [
            {
                "path": RETIRED_PROVIDER_INVENTORY_PATH,
                "summary": "historical inventory",
            }
        ],
        "workspace_state": {
            "generated_unreviewed": [RETIRED_PROVIDER_INVENTORY_PATH],
            "unrelated_dirty_changes": [RETIRED_PROVIDER_INVENTORY_PATH],
        },
        "task_id": "residual-fixture",
    }

    def legacy_fixture(
        *,
        snapshot: dict[str, object] | None = None,
        schema_version: str = LEGACY_V2_SCHEMA,
        digest: str | None = None,
    ) -> str:
        payload = snapshot or legacy_snapshot
        envelope = {
            "implementation_root": "/tmp/residual-fixture",
            "implementation_root_identity": "1" * 64,
            "revision": 1,
            "saved_at": "2026-07-27T00:00:00Z",
            "schema_version": schema_version,
            "snapshot": payload,
            "snapshot_sha256": digest
            or hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest(),
            "task_id": "residual-fixture",
        }
        control = json.dumps(
            envelope,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        return (
            "# fixture\n\n"
            "- 快照修订号：`1`\n"
            f"- Snapshot SHA-256：`{envelope['snapshot_sha256']}`\n\n"
            f"{LEGACY_CONTROL_BEGIN}\n"
            "```json\n"
            f"{control}\n"
            "```\n"
            f"{LEGACY_CONTROL_END}\n"
        )

    problems.extend(
        _assert_fixture(
            "digest-bound v2 historical inventory",
            legacy_relative,
            legacy_fixture(),
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "v2 narrative remains forbidden",
            legacy_relative,
            f"active {RETIRED_PROVIDER_WORD} narrative\n" + legacy_fixture(),
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "v2 wrong digest remains forbidden",
            legacy_relative,
            legacy_fixture(digest="0" * 64),
            should_fail=True,
        )
    )
    other_key_snapshot = json.loads(json.dumps(legacy_snapshot))
    other_key_snapshot["notes"] = RETIRED_PROVIDER_INVENTORY_PATH
    problems.extend(
        _assert_fixture(
            "v2 other key remains forbidden",
            legacy_relative,
            legacy_fixture(snapshot=other_key_snapshot),
            should_fail=True,
        )
    )
    duplicate_control = legacy_fixture() + legacy_fixture()
    problems.extend(
        _assert_fixture(
            "v2 duplicate control remains forbidden",
            legacy_relative,
            duplicate_control,
            should_fail=True,
        )
    )
    duplicate_key = legacy_fixture().replace(
        '  "revision": 1,\n',
        '  "revision": 1,\n  "revision": 1,\n',
        1,
    )
    problems.extend(
        _assert_fixture(
            "v2 duplicate JSON key remains forbidden",
            legacy_relative,
            duplicate_key,
            should_fail=True,
        )
    )
    for schema_version in (
        "wuyong-project-task-context/v3",
        "wuyong-project-task-context/v4",
    ):
        problems.extend(
            _assert_fixture(
                f"{schema_version} inventory is not legacy-allowlisted",
                legacy_relative,
                legacy_fixture(schema_version=schema_version),
                should_fail=True,
            )
        )
    problems.extend(
        _assert_fixture(
            "readonly upstream source",
            "wuyong-check-version/scripts/check_versions.py",
            f'upstream = "{OFFICIAL_REPOSITORY_URL}"\n',
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "readonly source cannot hide plugin id",
            "wuyong-check-version/scripts/check_versions.py",
            f'plugin = "{RETIRED_PROVIDER_WORD}@openai-curated"\n',
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "readonly source contract test",
            READONLY_SOURCE_TEST,
            '"wuyong-check-version": {\n'
            f'    "intent_terms": ("{RETIRED_PROVIDER_WORD}", "cli-anything"),\n'
            "}\n",
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "unrelated provider test cannot use readonly allowlist",
            READONLY_SOURCE_TEST,
            f'provider_id = "{RETIRED_PROVIDER_WORD}"\n',
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "external source link",
            EXTERNAL_SOURCE_DOC,
            f"- 官方仓库：{OFFICIAL_REPOSITORY_URL}\n",
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "official readonly audit source",
            OFFICIAL_AUDIT_DOC,
            f"- GitHub official source（只读 no-vendor）：{OFFICIAL_REPOSITORY_URL}\n",
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "official readonly source may name historical method provider",
            EXTERNAL_SOURCE_DOC,
            f"- historical external method provider；"
            f"GitHub official source（只读 no-vendor）：{OFFICIAL_REPOSITORY_URL}\n",
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "audit source cannot retain runtime adapter",
            OFFICIAL_AUDIT_DOC,
            f"- GitHub official source adapter：{OFFICIAL_REPOSITORY_URL}\n",
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "audit URL requires source semantics",
            OFFICIAL_AUDIT_DOC,
            f"- external method entry：{OFFICIAL_REPOSITORY_URL}\n",
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "active method provider wording",
            "prompt-packs/index.md",
            "Managed Workflow 与外部方法 provider 按需启用\n",
            should_fail=True,
        )
    )
    problems.extend(
        _assert_fixture(
            "historical release note",
            "RELEASE_NOTES_V8.4.md",
            f"{RETIRED_PROVIDER_WORD}_required: false\n"
            + "Method"
            + "Invocation\n",
            should_fail=False,
        )
    )
    problems.extend(
        _assert_fixture(
            "nested release note is not historical allowlist",
            "docs/RELEASE_NOTES_V8.4.md",
            f"{RETIRED_PROVIDER_WORD}_required: false\n",
            should_fail=True,
        )
    )
    if _forbidden_path_rule(
        f"test/test_{RETIRED_PROVIDER_WORD}_route_contract.py"
    ) is None:
        problems.append("retired filename fixture was not rejected")
    if _forbidden_path_rule("wuyong-task-wizard/schemas/wuyong-method-invocation.schema.json") is None:
        problems.append("retired method-invocation path fixture was not rejected")
    try:
        files = _git_files(root)
    except RuntimeError as exc:
        problems.append(str(exc))
    else:
        if SELF_PATH not in files:
            problems.append("git ls-files enumeration did not include this selftest")
        if ACTIVE_TASK_CONTEXT_SOURCE not in files:
            problems.append("git ls-files enumeration did not include active Task Context source")
    if problems:
        print("FAIL: strong-model Wizard residual guard internal selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS: strong-model Wizard residual guard internal selftest")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run guard fixtures without requiring the repository migration to be complete",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.self_test:
        return run_internal_selftest(root)
    try:
        violations, inspected = scan_repository(root)
    except (OSError, RuntimeError) as exc:
        print(f"FAIL: strong-model Wizard residual guard could not scan repository: {exc}")
        return 2
    if violations:
        print(
            "FAIL: strong-model Wizard residual guard "
            f"found {len(violations)} violation(s) across {inspected} readable repository files"
        )
        for violation in violations:
            print(f"- {violation.render()}")
        return 1
    print(
        "PASS: strong-model Wizard residual guard "
        f"inspected {inspected} readable repository files"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
