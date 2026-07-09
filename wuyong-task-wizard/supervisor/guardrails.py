"""Boundary guardrails for supervisor-dispatched tasks."""

from __future__ import annotations

import fnmatch
from pathlib import PurePosixPath
from typing import Iterable

from .compat import dataclass
from .models import Task


@dataclass(slots=True)
class Violation:
    code: str
    message: str
    path: str = ""
    severity: str = "error"

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message, "path": self.path, "severity": self.severity}


def _norm(path: str) -> str:
    return path.replace("\\", "/").strip("/")


def _matches(path: str, pattern: str) -> bool:
    normalized = _norm(path)
    normalized_pattern = _norm(pattern)
    if not normalized_pattern:
        return False
    if normalized_pattern in {"*", "**"}:
        return True
    if normalized == normalized_pattern:
        return True
    if normalized_pattern.endswith("/**"):
        root = normalized_pattern[:-3].rstrip("/")
        return normalized == root or normalized.startswith(root + "/")
    if not any(char in normalized_pattern for char in "*?[]") and normalized.startswith(normalized_pattern.rstrip("/") + "/"):
        return True
    patterns = {normalized_pattern}
    if "/**/" in normalized_pattern:
        patterns.add(normalized_pattern.replace("/**/", "/"))
    return any(fnmatch.fnmatchcase(normalized, item) or PurePosixPath(normalized).match(item) for item in patterns)


def _inside_any(path: str, roots: Iterable[str]) -> bool:
    normalized = _norm(path)
    normalized_roots = [_norm(root) for root in roots if _norm(root)]
    if not normalized_roots or "." in normalized_roots:
        return True
    return any(normalized == root or normalized.startswith(root.rstrip("/") + "/") or _matches(normalized, root) for root in normalized_roots)


DEFAULT_FORBIDDEN_PATHS = (".wuyong/supervisor/**",)


class GuardrailEngine:
    def __init__(
        self,
        max_progress_when_unverified: int = 99,
        codex_context_markdown_only: bool = True,
        require_evidence: bool = True,
        require_verification_commands: bool = True,
        forbid_unrelated_rewrite: bool = True,
    ):
        self.max_progress_when_unverified = max_progress_when_unverified
        self.codex_context_markdown_only = codex_context_markdown_only
        self.require_evidence = require_evidence
        self.require_verification_commands = require_verification_commands
        self.forbid_unrelated_rewrite = forbid_unrelated_rewrite

    def validate_task(self, task: Task) -> list[Violation]:
        violations: list[Violation] = []
        forbidden = self._forbidden_patterns(task)
        if not task.allowed_paths:
            violations.append(Violation("missing-allowed-paths", "task must declare allowed_paths"))
        if not task.success_criteria:
            violations.append(Violation("missing-success-criteria", "task must declare success_criteria"))
        for path in task.allowed_paths:
            if any(_matches(path, pattern) for pattern in forbidden):
                violations.append(Violation("allowed-overlaps-forbidden", "allowed path overlaps forbidden path", path))
        return violations

    def validate_changed_files(self, task: Task, changed_files: list[str]) -> list[Violation]:
        violations: list[Violation] = []
        forbidden = self._forbidden_patterns(task)
        for changed in changed_files:
            normalized = _norm(changed)
            if any(_matches(normalized, pattern) for pattern in forbidden):
                violations.append(Violation("forbidden-path-changed", "changed file is forbidden", changed))
            if self.forbid_unrelated_rewrite and not _inside_any(normalized, task.allowed_paths):
                violations.append(Violation("outside-allowed-path", "changed file is outside allowed_paths", changed))
            if self.codex_context_markdown_only and self._is_codex_context_non_markdown(normalized):
                violations.append(Violation("codex-context-non-markdown", "codex_context only allows Markdown files", changed))
        return violations

    def render_prompt_constraints(self, task: Task) -> str:
        return "\n".join(
            [
                "Hard rules:",
                "1. Only edit files directly related to the assigned task.",
                "2. Do not modify forbidden paths.",
                "3. codex_context may contain Markdown files only.",
                "4. Report unrelated issues instead of fixing them.",
                "5. Record verification commands.",
                "6. Output result.json.",
                "7. Do not claim completion when incomplete.",
                f"8. Do not report 100% progress before verification; max unverified progress is {self.max_progress_when_unverified}%.",
                "",
                "Allowed paths:",
                *(f"- {path}" for path in task.allowed_paths),
                "",
                "Forbidden paths:",
                *(f"- {path}" for path in self._forbidden_patterns(task)),
            ]
        )

    def assert_codex_context_markdown_only(self, paths: list[str]) -> None:
        violations = [
            path
            for path in paths
            if self.codex_context_markdown_only and self._is_codex_context_non_markdown(_norm(path))
        ]
        if violations:
            raise ValueError(f"codex_context only allows Markdown files: {violations}")

    def _is_codex_context_non_markdown(self, path: str) -> bool:
        parts = PurePosixPath(_norm(path)).parts
        return "codex_context" in parts and not path.endswith(".md")

    def _forbidden_patterns(self, task: Task) -> list[str]:
        seen: set[str] = set()
        patterns: list[str] = []
        for pattern in [*task.forbidden_paths, *DEFAULT_FORBIDDEN_PATHS]:
            normalized = _norm(pattern)
            if normalized and normalized not in seen:
                seen.add(normalized)
                patterns.append(pattern)
        return patterns
