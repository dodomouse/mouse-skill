#!/usr/bin/env python3
"""Deterministic extension and parity rules for the protected healthcheck.

The SafeNet-protected ``run_all_checks.py`` remains the executable owner of
healthcheck selection, execution, status classification, and reporting.  This
module owns only the bounded repository-side extension. Protected mirrors are
materialized exclusively through the repository's fixed synchronization flow.

No caller-provided command, environment variable, or path can extend the plan.
The canonical ``.source`` plan and the effective protected plan must otherwise
match exactly before any healthcheck command is executed.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import stat
import sys
from types import ModuleType
from typing import Any, Callable, Iterable, Mapping, Sequence


PYTHON_TOKEN = "<python>"
DECISION_GRAPH_CHECK_NAME = "decision-graph-selftest"
INFRASTRUCTURE_ERROR = 2
CANONICAL_SOURCE_RELATIVE_PATH = Path("scripts") / "run_all_checks.py.source"
SOURCE_ROOT = Path(__file__).resolve().parent.parent
CANONICAL_SOURCE_SHA256 = "sha256:458fdb6432657c770625ede3d3ebcbb76a9def44232da6ec05dc556323525834"
MAX_CANONICAL_SOURCE_BYTES = 1024 * 1024


class PlanContractError(RuntimeError):
    """Raised when a protected plan cannot be extended without ambiguity."""


@dataclass(frozen=True)
class RequiredProtectedCheck:
    name: str
    command: tuple[str, ...]
    timeout_seconds: int | float
    parallel_safe: bool
    writes_repo: bool
    uses_global_codex_home: bool
    resource_class: tuple[str, ...]
    required: bool
    platforms: tuple[str, ...]
    warning_policy: str
    quick_after: str
    full_after: str

    def checklike(self, python_executable: str, normalize_check_spec: Normalizer) -> Any:
        argv = list(self.command)
        if not argv or argv[0] != PYTHON_TOKEN:
            raise PlanContractError(f"required protected check {self.name} is not a Python argv")
        argv[0] = python_executable
        prototype = normalize_check_spec((self.name, argv))
        return type(prototype)(
            name=self.name,
            command=argv,
            timeout_seconds=self.timeout_seconds,
            parallel_safe=self.parallel_safe,
            writes_repo=self.writes_repo,
            uses_global_codex_home=self.uses_global_codex_home,
            resource_class=self.resource_class,
            required=self.required,
            platforms=self.platforms,
            warning_policy=self.warning_policy,
        )


SUMMARY_EVIDENCE_CHECK_NAMES = frozenset({DECISION_GRAPH_CHECK_NAME})


@dataclass(frozen=True)
class NormalizedCheckSpec:
    name: str
    command_kind: str
    command: tuple[str, ...] | str | dict[str, tuple[str, ...]]
    timeout_seconds: float | None
    parallel_safe: bool
    writes_repo: bool
    uses_global_codex_home: bool
    resource_class: tuple[str, ...]
    required: bool
    platforms: tuple[str, ...]
    warning_policy: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "command_kind": self.command_kind,
            "command": (
                list(self.command)
                if isinstance(self.command, tuple)
                else {
                    platform_name: list(argv)
                    for platform_name, argv in self.command.items()
                }
                if isinstance(self.command, dict)
                else self.command
            ),
            "timeout_seconds": self.timeout_seconds,
            "parallel_safe": self.parallel_safe,
            "writes_repo": self.writes_repo,
            "uses_global_codex_home": self.uses_global_codex_home,
            "resource_class": list(self.resource_class),
            "required": self.required,
            "platforms": list(self.platforms),
            "warning_policy": self.warning_policy,
        }


@dataclass(frozen=True)
class PlanParityReport:
    mode: str
    status: str
    source_count: int
    protected_base_count: int
    protected_effective_count: int
    source_only: tuple[str, ...]
    protected_only: tuple[str, ...]
    changed_specs: tuple[str, ...]
    duplicate_names: tuple[str, ...]
    order_mismatch: bool
    problems: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "status": self.status,
            "source_count": self.source_count,
            "protected_base_count": self.protected_base_count,
            "protected_effective_count": self.protected_effective_count,
            "source_only": list(self.source_only),
            "protected_only": list(self.protected_only),
            "changed_specs": list(self.changed_specs),
            "duplicate_names": list(self.duplicate_names),
            "order_mismatch": self.order_mismatch,
            "problems": list(self.problems),
        }


@dataclass(frozen=True)
class PlanProjection:
    """Signed plan identity for one protected healthcheck builder variant."""

    key: str
    mode: str
    source_count: int
    protected_base_count: int
    protected_base_digest: str
    source_plan_digest: str
    include_composite_audit: bool = False
    include_current_install: bool = False
    include_frontend_build: bool = False
    require_frontend_build: bool = False

    def default_kwargs(self) -> dict[str, bool]:
        return {
            "include_composite_audit": self.include_composite_audit,
            "include_current_install": self.include_current_install,
            "include_frontend_build": self.include_frontend_build,
            "require_frontend_build": self.require_frontend_build,
        }


Normalizer = Callable[[Any], Any]


def required_checklike(
    name: str,
    python_executable: str,
    *,
    normalize_check_spec: Normalizer,
    required_checks: Sequence[RequiredProtectedCheck] | None = None,
) -> Any:
    definitions = (
        tuple(required_checks)
        if required_checks is not None
        else load_source_required_checks(SOURCE_ROOT)
    )
    matches = [item for item in definitions if item.name == name]
    if len(matches) != 1:
        raise PlanContractError(
            f"expected one protected healthcheck extension {name}, found {len(matches)}"
        )
    return matches[0].checklike(python_executable, normalize_check_spec)


def _normalize_command(
    command: Any,
    python_executable: str,
    *,
    platform_command_type: type[Any] | None,
) -> tuple[str, tuple[str, ...] | str | dict[str, tuple[str, ...]]]:
    if platform_command_type is not None and type(command) is platform_command_type:
        projected: dict[str, tuple[str, ...]] = {}
        for platform_name in ("windows", "linux", "macos"):
            argv = getattr(command, platform_name, None)
            if (
                type(argv) is not tuple
                or not argv
                or not all(type(item) is str and item for item in argv)
                or not argv[0].strip()
            ):
                raise PlanContractError(
                    f"platform healthcheck command has invalid {platform_name} argv"
                )
            projected[platform_name] = tuple(argv)
        return "platform", projected
    if type(command) is str:
        if not command.strip():
            raise PlanContractError("healthcheck shell command must not be empty")
        return "shell", command
    if (
        type(command) not in {list, tuple}
        or not command
        or not all(type(item) is str and item for item in command)
        or not command[0].strip()
    ):
        raise PlanContractError("healthcheck command must be an argv list or string")
    argv = list(command)
    if argv and Path(argv[0]).resolve() == Path(python_executable).resolve():
        argv[0] = PYTHON_TOKEN
    return "argv", tuple(argv)


def normalize_spec(
    check: Any,
    *,
    normalize_check_spec: Normalizer,
    python_executable: str,
    platform_command_type: type[Any] | None = None,
) -> NormalizedCheckSpec:
    spec = normalize_check_spec(check)
    command_kind, command = _normalize_command(
        spec.command,
        python_executable,
        platform_command_type=platform_command_type,
    )
    required = getattr(spec, "required", None)
    platforms = getattr(spec, "platforms", None)
    warning_policy = getattr(spec, "warning_policy", None)
    name = getattr(spec, "name", None)
    timeout_seconds = getattr(spec, "timeout_seconds", None)
    parallel_safe = getattr(spec, "parallel_safe", None)
    writes_repo = getattr(spec, "writes_repo", None)
    uses_global_codex_home = getattr(spec, "uses_global_codex_home", None)
    resource_class = getattr(spec, "resource_class", None)
    if type(name) is not str or not name.strip():
        raise PlanContractError("healthcheck name must be a non-empty string")
    if timeout_seconds is not None and (
        type(timeout_seconds) not in {int, float}
        or timeout_seconds <= 0
        or timeout_seconds > 86_400
        or (type(timeout_seconds) is float and not math.isfinite(timeout_seconds))
    ):
        raise PlanContractError("healthcheck timeout must be a finite positive number")
    if any(
        type(value) is not bool
        for value in (parallel_safe, writes_repo, uses_global_codex_home, required)
    ):
        raise PlanContractError("healthcheck execution flags must be boolean")
    if (
        type(resource_class) is not tuple
        or not resource_class
        or not all(type(item) is str and item for item in resource_class)
        or len(set(resource_class)) != len(resource_class)
    ):
        raise PlanContractError("healthcheck resource classes must be a unique non-empty tuple")
    if (
        type(platforms) is not tuple
        or not platforms
        or not all(type(item) is str and item for item in platforms)
        or len(set(platforms)) != len(platforms)
        or any(item not in {"windows", "linux", "macos"} for item in platforms)
    ):
        raise PlanContractError("healthcheck platforms must be a unique supported tuple")
    if type(warning_policy) is not str or warning_policy not in {
        "diagnostic",
        "coverage_partial",
    }:
        raise PlanContractError("healthcheck warning_policy is invalid")
    return NormalizedCheckSpec(
        name=name,
        command_kind=command_kind,
        command=command,
        timeout_seconds=timeout_seconds,
        parallel_safe=parallel_safe,
        writes_repo=writes_repo,
        uses_global_codex_home=uses_global_codex_home,
        resource_class=resource_class,
        required=required,
        platforms=tuple(platforms),
        warning_policy=warning_policy,
    )


def normalize_plan(
    checks: Iterable[Any],
    *,
    normalize_check_spec: Normalizer,
    python_executable: str,
    platform_command_type: type[Any] | None = None,
) -> tuple[NormalizedCheckSpec, ...]:
    return tuple(
        normalize_spec(
            check,
            normalize_check_spec=normalize_check_spec,
            python_executable=python_executable,
            platform_command_type=platform_command_type,
        )
        for check in checks
    )


def plan_digest(specs: Sequence[NormalizedCheckSpec]) -> str:
    material = json.dumps(
        [spec.to_dict() for spec in specs],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(material).hexdigest()


def _duplicates(specs: Sequence[NormalizedCheckSpec]) -> tuple[str, ...]:
    names = [spec.name for spec in specs]
    return tuple(sorted({name for name in names if names.count(name) > 1}))


def augment_plan(
    mode: str,
    checks: Sequence[Any],
    *,
    normalize_check_spec: Normalizer,
    python_executable: str,
    platform_command_type: type[Any] | None = None,
    required_checks: Sequence[RequiredProtectedCheck] | None = None,
) -> list[Any]:
    """Return the protected base plan plus the source-owned fixed extension."""

    definitions = (
        tuple(required_checks)
        if required_checks is not None
        else load_source_required_checks(SOURCE_ROOT)
    )
    if mode not in {"quick", "full"}:
        raise PlanContractError(f"unsupported protected healthcheck mode: {mode}")
    extended = list(checks)
    normalized = normalize_plan(
        extended,
        normalize_check_spec=normalize_check_spec,
        python_executable=python_executable,
        platform_command_type=platform_command_type,
    )
    duplicates = _duplicates(normalized)
    if duplicates:
        raise PlanContractError(f"protected base plan has duplicate check names: {list(duplicates)}")

    for required in definitions:
        current = normalize_plan(
            extended,
            normalize_check_spec=normalize_check_spec,
            python_executable=python_executable,
            platform_command_type=platform_command_type,
        )
        current_names = [spec.name for spec in current]
        if required.name in current_names:
            existing = current[current_names.index(required.name)]
            expected = normalize_spec(
                required.checklike(python_executable, normalize_check_spec),
                normalize_check_spec=normalize_check_spec,
                python_executable=python_executable,
                platform_command_type=platform_command_type,
            )
            if existing != expected:
                raise PlanContractError(
                    f"protected base plan contains an invalid {required.name} spec"
                )
            continue
        anchor = required.quick_after if mode == "quick" else required.full_after
        anchor_indexes = [index for index, name in enumerate(current_names) if name == anchor]
        if len(anchor_indexes) != 1:
            raise PlanContractError(
                f"protected {mode} plan requires exactly one anchor {anchor}, found {len(anchor_indexes)}"
            )
        extended.insert(
            anchor_indexes[0] + 1,
            required.checklike(python_executable, normalize_check_spec),
        )
    return extended


def _empty_report(mode: str, source_count: int, protected_base_count: int, problem: str) -> PlanParityReport:
    return PlanParityReport(
        mode=mode,
        status="fail",
        source_count=source_count,
        protected_base_count=protected_base_count,
        protected_effective_count=protected_base_count,
        source_only=(),
        protected_only=(),
        changed_specs=(),
        duplicate_names=(),
        order_mismatch=False,
        problems=(problem,),
    )


def compare_plans(
    mode: str,
    source_checks: Sequence[Any],
    protected_base_checks: Sequence[Any],
    *,
    source_normalizer: Normalizer,
    protected_normalizer: Normalizer,
    python_executable: str,
    source_platform_command_type: type[Any] | None = None,
    protected_platform_command_type: type[Any] | None = None,
    required_checks: Sequence[RequiredProtectedCheck] | None = None,
) -> PlanParityReport:
    """Compare the authored source plan with the effective protected plan."""

    definitions = (
        tuple(required_checks)
        if required_checks is not None
        else load_source_required_checks(SOURCE_ROOT)
    )
    try:
        source = normalize_plan(
            source_checks,
            normalize_check_spec=source_normalizer,
            python_executable=python_executable,
            platform_command_type=source_platform_command_type,
        )
        protected_base = normalize_plan(
            protected_base_checks,
            normalize_check_spec=protected_normalizer,
            python_executable=python_executable,
            platform_command_type=protected_platform_command_type,
        )
        effective_checklikes = augment_plan(
            mode,
            protected_base_checks,
            normalize_check_spec=protected_normalizer,
            python_executable=python_executable,
            platform_command_type=protected_platform_command_type,
            required_checks=definitions,
        )
        effective = normalize_plan(
            effective_checklikes,
            normalize_check_spec=protected_normalizer,
            python_executable=python_executable,
            platform_command_type=protected_platform_command_type,
        )
    except (AttributeError, OSError, PlanContractError, TypeError, ValueError) as exc:
        return _empty_report(mode, len(source_checks), len(protected_base_checks), str(exc))

    source_duplicates = _duplicates(source)
    protected_duplicates = _duplicates(protected_base)
    effective_duplicates = _duplicates(effective)
    duplicates = tuple(sorted(set(source_duplicates + protected_duplicates + effective_duplicates)))
    source_by_name = {spec.name: spec for spec in source}
    effective_by_name = {spec.name: spec for spec in effective}
    source_only = tuple(sorted(set(source_by_name) - set(effective_by_name)))
    protected_only = tuple(sorted(set(effective_by_name) - set(source_by_name)))
    changed = tuple(
        sorted(
            name
            for name in set(source_by_name) & set(effective_by_name)
            if source_by_name[name] != effective_by_name[name]
        )
    )
    order_mismatch = not source_only and not protected_only and not changed and source != effective
    problems: list[str] = []
    if duplicates:
        problems.append(f"duplicate check names: {list(duplicates)}")
    if source_only:
        problems.append(f"source-only checks: {list(source_only)}")
    if protected_only:
        problems.append(f"unauthorized protected checks: {list(protected_only)}")
    if changed:
        problems.append(f"changed check specs: {list(changed)}")
    if order_mismatch:
        problems.append("source and effective protected check order differs")

    required_expected = {
        item.name: normalize_spec(
            item.checklike(python_executable, source_normalizer),
            normalize_check_spec=source_normalizer,
            python_executable=python_executable,
            platform_command_type=source_platform_command_type,
        )
        for item in definitions
    }
    for name, expected in required_expected.items():
        source_matches = [spec for spec in source if spec.name == name]
        effective_matches = [spec for spec in effective if spec.name == name]
        if source_matches != [expected]:
            problems.append(f"source required check is missing or invalid: {name}")
        if effective_matches != [expected]:
            problems.append(f"effective protected required check is missing or invalid: {name}")

    return PlanParityReport(
        mode=mode,
        status="pass" if not problems else "fail",
        source_count=len(source),
        protected_base_count=len(protected_base),
        protected_effective_count=len(effective),
        source_only=source_only,
        protected_only=protected_only,
        changed_specs=changed,
        duplicate_names=duplicates,
        order_mismatch=order_mismatch,
        problems=tuple(problems),
    )


def project_evidence_checks(checks: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Project bounded named execution evidence without command output or paths."""

    evidence: list[dict[str, Any]] = []
    for check in checks:
        if check.get("name") not in SUMMARY_EVIDENCE_CHECK_NAMES:
            continue
        projected: dict[str, Any] = {
            "name": str(check.get("name", "")),
            "status": str(check.get("status", "")),
            "returncode": check.get("returncode"),
        }
        for line in reversed(str(check.get("stdout_tail", "")).splitlines()):
            try:
                payload = json.loads(line)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(payload, dict):
                continue
            tests = payload.get("tests")
            if isinstance(tests, int) and not isinstance(tests, bool) and tests >= 0:
                projected.update(
                    {
                        "selftest_status": payload.get("status"),
                        "tests": tests,
                        "failures": payload.get("failures"),
                        "errors": payload.get("errors"),
                        "skipped": payload.get("skipped"),
                    }
                )
            break
        evidence.append(projected)
    return evidence


def validate_decision_graph_evidence(evidence_checks: Iterable[Mapping[str, Any]]) -> list[str]:
    matches = [item for item in evidence_checks if item.get("name") == DECISION_GRAPH_CHECK_NAME]
    problems: list[str] = []
    if len(matches) != 1:
        problems.append(f"expected exactly one {DECISION_GRAPH_CHECK_NAME} outcome, found {len(matches)}")
    elif (
        matches[0].get("status") != "PASS"
        or type(matches[0].get("returncode")) is not int
        or matches[0].get("returncode") != 0
    ):
        problems.append(
            f"{DECISION_GRAPH_CHECK_NAME} must be PASS with returncode 0, "
            f"got {matches[0].get('status')}/{matches[0].get('returncode')}"
        )
    elif matches[0].get("selftest_status") != "pass":
        problems.append(
            f"{DECISION_GRAPH_CHECK_NAME} must report selftest_status=pass, "
            f"got {matches[0].get('selftest_status')}"
        )
    elif any(
        type(matches[0].get(field)) is not int or matches[0].get(field) < 0
        for field in ("tests", "failures", "errors", "skipped")
    ):
        problems.append(
            f"{DECISION_GRAPH_CHECK_NAME} must report non-negative integer result counts"
        )
    elif matches[0].get("failures") != 0 or matches[0].get("errors") != 0:
        problems.append(
            f"{DECISION_GRAPH_CHECK_NAME} reported failures/errors: "
            f"{matches[0].get('failures')}/{matches[0].get('errors')}"
        )
    return problems


def _is_indirect(path: Path, observed: os.stat_result | None = None) -> bool:
    try:
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            return True
        value = observed or path.lstat()
        attributes = int(getattr(value, "st_file_attributes", 0))
        reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
        return bool(reparse_flag and attributes & reparse_flag)
    except OSError:
        return True


def _canonical_source_text(root: Path) -> str:
    """Read normalized authored source without importing or executing it."""

    resolved_root = root.resolve(strict=True)
    path = root / CANONICAL_SOURCE_RELATIVE_PATH
    before = path.lstat()
    if _is_indirect(path, before) or not stat.S_ISREG(before.st_mode):
        raise PlanContractError(f"canonical healthcheck source is not a direct regular file: {path}")
    resolved_path = path.resolve(strict=True)
    try:
        resolved_path.relative_to(resolved_root)
    except ValueError as exc:
        raise PlanContractError(f"canonical healthcheck source escapes repository root: {path}") from exc

    flags = os.O_RDONLY | int(getattr(os, "O_BINARY", 0)) | int(getattr(os, "O_NOFOLLOW", 0))
    descriptor = os.open(resolved_path, flags)
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise PlanContractError(f"canonical healthcheck source is not a regular file: {path}")
        if opened.st_size > MAX_CANONICAL_SOURCE_BYTES:
            raise PlanContractError(
                f"canonical healthcheck source exceeds {MAX_CANONICAL_SOURCE_BYTES} bytes"
            )
        chunks: list[bytes] = []
        remaining = MAX_CANONICAL_SOURCE_BYTES + 1
        while remaining > 0:
            chunk = os.read(descriptor, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        content = b"".join(chunks)
        if len(content) > MAX_CANONICAL_SOURCE_BYTES:
            raise PlanContractError(
                f"canonical healthcheck source exceeds {MAX_CANONICAL_SOURCE_BYTES} bytes"
            )
    finally:
        os.close(descriptor)

    after = path.lstat()
    before_identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
    after_identity = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
    opened_identity = (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
    if _is_indirect(path, after) or before_identity != opened_identity or opened_identity != after_identity:
        raise PlanContractError("canonical healthcheck source changed during digest validation")
    try:
        source_text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PlanContractError("canonical healthcheck source is not valid UTF-8") from exc
    if "\x00" in source_text:
        raise PlanContractError("canonical healthcheck source contains a NUL character")
    return source_text.replace("\r\n", "\n").replace("\r", "\n")


def canonical_source_digest(root: Path) -> str:
    logical_source = _canonical_source_text(root).encode("utf-8")
    return "sha256:" + hashlib.sha256(logical_source).hexdigest()


def _valid_digest(value: Any) -> bool:
    if not isinstance(value, str) or not value.startswith("sha256:") or len(value) != 71:
        return False
    return all(character in "0123456789abcdef" for character in value[7:])


def _load_source_projection_payload(root: Path) -> dict[str, Any]:
    source_text = _canonical_source_text(root)
    observed_digest = "sha256:" + hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    if observed_digest != CANONICAL_SOURCE_SHA256:
        raise PlanContractError(
            "canonical healthcheck source sha256 drift: "
            f"expected={CANONICAL_SOURCE_SHA256}, observed={observed_digest}"
        )
    try:
        tree = ast.parse(source_text, filename=str(CANONICAL_SOURCE_RELATIVE_PATH))
    except SyntaxError as exc:
        raise PlanContractError(f"canonical healthcheck source cannot be parsed: {exc}") from exc
    candidates: list[ast.AST] = []
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "PROTECTED_PLAN_PROJECTION"
            for target in statement.targets
        ):
            candidates.append(statement.value)
        elif (
            isinstance(statement, ast.AnnAssign)
            and isinstance(statement.target, ast.Name)
            and statement.target.id == "PROTECTED_PLAN_PROJECTION"
            and statement.value is not None
        ):
            candidates.append(statement.value)
    if len(candidates) != 1:
        raise PlanContractError(
            "canonical source must declare exactly one literal PROTECTED_PLAN_PROJECTION"
        )
    try:
        payload = ast.literal_eval(candidates[0])
    except (TypeError, ValueError) as exc:
        raise PlanContractError("PROTECTED_PLAN_PROJECTION must be a static literal") from exc
    if not isinstance(payload, dict) or set(payload) != {
        "schema_version",
        "required_checks",
        "plans",
    }:
        raise PlanContractError("PROTECTED_PLAN_PROJECTION has invalid top-level fields")
    if payload.get("schema_version") != "wuyong-protected-healthcheck-plan-projection/v3":
        raise PlanContractError("PROTECTED_PLAN_PROJECTION schema_version is invalid")
    return payload


def load_source_required_checks(root: Path) -> tuple[RequiredProtectedCheck, ...]:
    """Parse the one source-owned protected extension without executing source."""

    payload = _load_source_projection_payload(root)
    rows = payload.get("required_checks")
    if not isinstance(rows, tuple) or len(rows) != 1:
        raise PlanContractError("PROTECTED_PLAN_PROJECTION must declare one required check")
    required_fields = {
        "name",
        "command",
        "timeout_seconds",
        "parallel_safe",
        "writes_repo",
        "uses_global_codex_home",
        "resource_class",
        "required",
        "platforms",
        "warning_policy",
        "quick_after",
        "full_after",
    }
    row = rows[0]
    if not isinstance(row, dict) or set(row) != required_fields:
        raise PlanContractError("PROTECTED_PLAN_PROJECTION required check fields are invalid")
    command = row.get("command")
    timeout = row.get("timeout_seconds")
    resources = row.get("resource_class")
    platforms = row.get("platforms")
    if row.get("name") != DECISION_GRAPH_CHECK_NAME:
        raise PlanContractError("the only protected extension must be decision-graph-selftest")
    if command != (PYTHON_TOKEN, "scripts/run_decision_graph_selftest.py"):
        raise PlanContractError("the protected Decision Graph command is invalid")
    if (
        not isinstance(timeout, (int, float))
        or isinstance(timeout, bool)
        or timeout <= 0
        or timeout > 3600
    ):
        raise PlanContractError("the protected Decision Graph timeout is invalid")
    if not all(
        isinstance(row.get(field), bool)
        for field in ("parallel_safe", "writes_repo", "uses_global_codex_home")
    ):
        raise PlanContractError("the protected Decision Graph execution flags are invalid")
    if (
        type(resources) is not tuple
        or not resources
        or not all(type(item) is str and item for item in resources)
        or len(set(resources)) != len(resources)
    ):
        raise PlanContractError("the protected Decision Graph resource classes are invalid")
    if row.get("required") is not True:
        raise PlanContractError("the protected Decision Graph check must be required")
    if platforms != ("windows", "linux", "macos"):
        raise PlanContractError("the protected Decision Graph platforms are invalid")
    if row.get("warning_policy") != "diagnostic":
        raise PlanContractError("the protected Decision Graph warning policy is invalid")
    if not all(
        isinstance(row.get(field), str) and row.get(field)
        for field in ("quick_after", "full_after")
    ):
        raise PlanContractError("the protected Decision Graph anchors are invalid")
    return (
        RequiredProtectedCheck(
            name=str(row["name"]),
            command=tuple(command),
            timeout_seconds=timeout,
            parallel_safe=bool(row["parallel_safe"]),
            writes_repo=bool(row["writes_repo"]),
            uses_global_codex_home=bool(row["uses_global_codex_home"]),
            resource_class=tuple(resources),
            required=True,
            platforms=tuple(platforms),
            warning_policy="diagnostic",
            quick_after=str(row["quick_after"]),
            full_after=str(row["full_after"]),
        ),
    )


def load_source_plan_projections(root: Path) -> tuple[PlanProjection, ...]:
    """Parse the source-owned literal projection with no source execution."""

    payload = _load_source_projection_payload(root)
    rows = payload.get("plans")
    if not isinstance(rows, tuple):
        raise PlanContractError("PROTECTED_PLAN_PROJECTION plans must be a literal tuple")

    required_fields = {
        "key",
        "mode",
        "source_count",
        "protected_base_count",
        "protected_base_digest",
        "source_plan_digest",
    }
    optional_fields = {
        "include_composite_audit",
        "include_current_install",
        "include_frontend_build",
        "require_frontend_build",
    }
    projections: list[PlanProjection] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not required_fields.issubset(row):
            raise PlanContractError(f"PROTECTED_PLAN_PROJECTION row {index} is incomplete")
        if set(row) - required_fields - optional_fields:
            raise PlanContractError(f"PROTECTED_PLAN_PROJECTION row {index} has unknown fields")
        if not all(isinstance(row.get(field, False), bool) for field in optional_fields):
            raise PlanContractError(f"PROTECTED_PLAN_PROJECTION row {index} has invalid options")
        source_count = row.get("source_count")
        base_count = row.get("protected_base_count")
        if (
            not isinstance(source_count, int)
            or isinstance(source_count, bool)
            or source_count < 0
            or not isinstance(base_count, int)
            or isinstance(base_count, bool)
            or base_count < 0
        ):
            raise PlanContractError(f"PROTECTED_PLAN_PROJECTION row {index} has invalid counts")
        if not _valid_digest(row.get("protected_base_digest")) or not _valid_digest(
            row.get("source_plan_digest")
        ):
            raise PlanContractError(f"PROTECTED_PLAN_PROJECTION row {index} has invalid digests")
        projection = PlanProjection(
            key=str(row.get("key", "")),
            mode=str(row.get("mode", "")),
            source_count=source_count,
            protected_base_count=base_count,
            protected_base_digest=str(row["protected_base_digest"]),
            source_plan_digest=str(row["source_plan_digest"]),
            include_composite_audit=row.get("include_composite_audit", False),
            include_current_install=row.get("include_current_install", False),
            include_frontend_build=row.get("include_frontend_build", False),
            require_frontend_build=row.get("require_frontend_build", False),
        )
        projections.append(projection)

    parsed = tuple(projections)
    keys = [projection.key for projection in parsed]
    duplicate_keys = sorted({key for key in keys if keys.count(key) > 1})
    if duplicate_keys:
        raise PlanContractError(f"PROTECTED_PLAN_PROJECTION has duplicate keys: {duplicate_keys}")
    expected_keys = {"quick", "current-install"}
    expected_keys.update(
        f"full-c{int(composite)}-i{int(current)}-f{frontend}"
        for composite in (False, True)
        for current in (False, True)
        for frontend in ("none", "run", "require")
    )
    if set(keys) != expected_keys:
        raise PlanContractError("PROTECTED_PLAN_PROJECTION does not cover every signed plan variant")
    for projection in parsed:
        if projection.include_frontend_build and projection.require_frontend_build:
            raise PlanContractError(f"{projection.key} selects two frontend modes")
        frontend = (
            "require"
            if projection.require_frontend_build
            else "run"
            if projection.include_frontend_build
            else "none"
        )
        if projection.mode == "quick":
            expected_key = "quick"
            if any(projection.default_kwargs().values()):
                raise PlanContractError("quick projection cannot declare full-plan options")
        elif projection.mode == "current-install":
            expected_key = "current-install"
            if any(projection.default_kwargs().values()):
                raise PlanContractError("current-install projection cannot declare full-plan options")
        elif projection.mode == "full":
            expected_key = (
                f"full-c{int(projection.include_composite_audit)}-"
                f"i{int(projection.include_current_install)}-f{frontend}"
            )
        else:
            raise PlanContractError(f"unsupported source plan projection mode: {projection.mode}")
        if projection.key != expected_key:
            raise PlanContractError(f"source plan projection key/options mismatch: {projection.key}")
        expected_delta = 2 if projection.include_current_install else 1
        if projection.source_count != projection.protected_base_count + expected_delta:
            raise PlanContractError(f"source plan projection count relation is invalid: {projection.key}")
    return parsed


def _projection_checks(projection: PlanProjection, protected_module: ModuleType) -> list[Any]:
    if projection.mode == "quick":
        return list(protected_module.quick_checks_raw())
    if projection.mode == "full":
        return list(protected_module.default_checks_raw(**projection.default_kwargs()))
    if projection.mode == "current-install":
        raw_builder = getattr(protected_module, "current_install_check_specs", None)
        if callable(raw_builder):
            return list(raw_builder())
        return list(protected_module.current_install_checks())
    raise PlanContractError(f"unsupported signed plan projection mode: {projection.mode}")


def _validate_projection(
    projection: PlanProjection,
    checks: Sequence[Any],
    protected_module: ModuleType,
    required_checks: Sequence[RequiredProtectedCheck],
) -> tuple[list[Any], bool]:
    normalized = normalize_plan(
        checks,
        normalize_check_spec=protected_module.normalize_check_spec,
        python_executable=sys.executable,
        platform_command_type=protected_module.PlatformCommand,
    )
    observed_digest = plan_digest(normalized)
    observed_count = len(normalized)
    if projection.mode == "current-install":
        if (
            observed_count != projection.source_count
            or observed_digest != projection.source_plan_digest
        ):
            raise PlanContractError(
                f"protected {projection.key} plan digest drift: "
                f"count={observed_count}, digest={observed_digest}"
            )
        return list(checks), True

    if (
        observed_count == projection.protected_base_count
        and observed_digest == projection.protected_base_digest
    ):
        materialized = False
    elif observed_count == projection.source_count and observed_digest == projection.source_plan_digest:
        materialized = True
    else:
        raise PlanContractError(
            f"protected {projection.key} base plan digest drift: "
            f"count={observed_count}, digest={observed_digest}"
        )

    effective = augment_plan(
        projection.mode,
        checks,
        normalize_check_spec=protected_module.normalize_check_spec,
        python_executable=sys.executable,
        platform_command_type=protected_module.PlatformCommand,
        required_checks=required_checks,
    )
    normalized_effective = normalize_plan(
        effective,
        normalize_check_spec=protected_module.normalize_check_spec,
        python_executable=sys.executable,
        platform_command_type=protected_module.PlatformCommand,
    )
    effective_digest = plan_digest(normalized_effective)
    if len(normalized_effective) != projection.source_count or effective_digest != projection.source_plan_digest:
        raise PlanContractError(
            f"effective protected {projection.key} plan digest drift: "
            f"count={len(normalized_effective)}, digest={effective_digest}"
        )
    return effective, materialized


def _default_projection(
    function: Callable[..., Any],
    args: Sequence[Any],
    kwargs: Mapping[str, Any],
    projection_by_key: Mapping[str, PlanProjection],
) -> PlanProjection:
    try:
        bound = inspect.signature(function).bind(*args, **dict(kwargs))
    except TypeError as exc:
        raise PlanContractError(f"invalid protected full plan arguments: {exc}") from exc
    bound.apply_defaults()
    values = bound.arguments
    option_names = (
        "include_composite_audit",
        "include_current_install",
        "include_frontend_build",
        "require_frontend_build",
    )
    if any(type(values.get(name)) is not bool for name in option_names):
        raise PlanContractError("protected full plan options must be boolean")
    composite = values["include_composite_audit"]
    current = values["include_current_install"]
    if values["require_frontend_build"]:
        frontend = "require"
    elif values["include_frontend_build"]:
        frontend = "run"
    else:
        frontend = "none"
    key = f"full-c{int(composite)}-i{int(current)}-f{frontend}"
    try:
        return projection_by_key[key]
    except KeyError as exc:
        raise PlanContractError(f"unsigned protected full plan variant: {key}") from exc


def _report(mode: str, projection: PlanProjection, problems: Sequence[str]) -> PlanParityReport:
    return PlanParityReport(
        mode=mode,
        status="pass" if not problems else "fail",
        source_count=projection.source_count,
        protected_base_count=projection.protected_base_count,
        protected_effective_count=projection.source_count,
        source_only=(),
        protected_only=(),
        changed_specs=(),
        duplicate_names=(),
        order_mismatch=False,
        problems=tuple(problems),
    )


def current_plan_reports(root: Path, protected_module: ModuleType) -> tuple[PlanParityReport, ...]:
    """Validate signed source and protected plan identities without executing source."""

    common_problems: list[str] = []
    quick_problems: list[str] = []
    full_problems: list[str] = []
    materialized_states: set[bool] = set()
    required_checks: tuple[RequiredProtectedCheck, ...] = ()
    projections: tuple[PlanProjection, ...] = ()
    observed_source_digest: str | None = None
    try:
        observed_source_digest = canonical_source_digest(root)
        if observed_source_digest != CANONICAL_SOURCE_SHA256:
            common_problems.append(
                "canonical healthcheck source sha256 drift: "
                f"expected={CANONICAL_SOURCE_SHA256}, observed={observed_source_digest}"
            )
        required_checks = load_source_required_checks(root)
        projections = load_source_plan_projections(root)
    except (OSError, PlanContractError) as exc:
        common_problems.append(str(exc))

    for projection in projections:
        try:
            checks = _projection_checks(projection, protected_module)
            _effective, materialized = _validate_projection(
                projection,
                checks,
                protected_module,
                required_checks,
            )
            if projection.mode != "current-install":
                materialized_states.add(materialized)
        except (AttributeError, OSError, PlanContractError, TypeError, ValueError) as exc:
            target = quick_problems if projection.mode == "quick" else full_problems
            target.append(f"{projection.key}: {exc}")
    if len(materialized_states) > 1:
        common_problems.append(
            "protected mirror materialization is inconsistent across quick/full plan variants"
        )

    try:
        final_source_digest = canonical_source_digest(root)
        if (
            observed_source_digest is None
            or final_source_digest != observed_source_digest
            or final_source_digest != CANONICAL_SOURCE_SHA256
        ):
            common_problems.append("canonical healthcheck source changed during validation")
    except (OSError, PlanContractError) as exc:
        common_problems.append(str(exc))

    projection_by_key = {item.key: item for item in projections}
    quick_projection = projection_by_key.get(
        "quick",
        PlanProjection("quick", "quick", 0, 0, "", ""),
    )
    full_projection = projection_by_key.get(
        "full-c0-i0-fnone",
        PlanProjection("full-c0-i0-fnone", "full", 0, 0, "", ""),
    )
    return (
        _report("quick", quick_projection, [*common_problems, *quick_problems]),
        _report("full", full_projection, [*common_problems, *full_problems]),
    )


def assert_current_plan_parity(root: Path, protected_module: ModuleType) -> tuple[PlanParityReport, ...]:
    reports = current_plan_reports(root, protected_module)
    failed = [report.to_dict() for report in reports if report.status != "pass"]
    if failed:
        raise PlanContractError(
            "canonical source and effective protected healthcheck plans differ: "
            + json.dumps(failed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        )
    return reports


def load_and_assert_current_plan(
    root: Path,
    protected_module: ModuleType,
) -> tuple[
    tuple[RequiredProtectedCheck, ...],
    tuple[PlanProjection, ...],
    tuple[PlanParityReport, ...],
]:
    """Return one fixed source contract after before/after parity validation."""

    before_required = load_source_required_checks(root)
    before_projections = load_source_plan_projections(root)
    reports = assert_current_plan_parity(root, protected_module)
    after_required = load_source_required_checks(root)
    after_projections = load_source_plan_projections(root)
    if before_required != after_required or before_projections != after_projections:
        raise PlanContractError("canonical healthcheck source changed during parity validation")
    return after_required, after_projections, reports


def install_effective_protected_plan(
    protected_module: ModuleType,
    required_checks: Sequence[RequiredProtectedCheck],
    projections: Sequence[PlanProjection],
    *,
    source_root: Path,
) -> None:
    """Install the fixed extension into one imported protected runner instance."""

    if getattr(protected_module, "_WUYONG_PROTECTED_PLAN_EXTENSION_APPLIED", False):
        raise PlanContractError("protected healthcheck extension was already applied")
    original_quick_raw = protected_module.quick_checks_raw
    original_default_raw = protected_module.default_checks_raw
    original_summarize = protected_module.summarize_result
    projection_by_key = {item.key: item for item in projections}
    if len(projection_by_key) != len(projections):
        raise PlanContractError("source plan projection has duplicate keys")

    def assert_source_contract() -> None:
        if (
            load_source_required_checks(source_root) != tuple(required_checks)
            or load_source_plan_projections(source_root) != tuple(projections)
        ):
            raise PlanContractError("canonical healthcheck source contract changed during execution")

    def quick_checks_raw() -> list[Any]:
        assert_source_contract()
        effective, _materialized = _validate_projection(
            projection_by_key["quick"],
            original_quick_raw(),
            protected_module,
            required_checks,
        )
        return effective

    def default_checks_raw(*args: Any, **kwargs: Any) -> list[Any]:
        assert_source_contract()
        projection = _default_projection(
            original_default_raw,
            args,
            kwargs,
            projection_by_key,
        )
        effective, _materialized = _validate_projection(
            projection,
            original_default_raw(*args, **kwargs),
            protected_module,
            required_checks,
        )
        return effective

    def summarize_result(result: dict[str, Any]) -> dict[str, Any]:
        assert_source_contract()
        summary = dict(original_summarize(result))
        summary["evidence_checks"] = project_evidence_checks(result.get("checks", []))
        return summary

    protected_module.quick_checks_raw = quick_checks_raw
    protected_module.default_checks_raw = default_checks_raw
    protected_module.summarize_result = summarize_result
    protected_module._WUYONG_PROTECTED_PLAN_EXTENSION_APPLIED = True
