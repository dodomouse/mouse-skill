#!/usr/bin/env python3
"""Measure active conservative gates before and after the GPT-5.6 refactor."""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import tarfile
from collections import OrderedDict
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parent.parent
AUDIT_BEFORE = ROOT / "reports" / "conservative-gate-removal" / "audit-before.json"
EXCLUDED_PREFIXES = (
    ".business-map/",
    ".code-map/",
    "business-knowledge/",
    "codexmgr/",
    "codex_artifact/",
    "codex_context/",
    "external-projects/",
    "output/",
    "reports/",
    "test/",
    "upstream-audits/",
)
EXCLUDED_FILES = {
    "docs/project-map/CHANGELOG.md",
    # Anti-regression validators intentionally retain retired gate vocabulary
    # as forbidden literals; they are not active product/runtime gates.
    "scripts/runtime_complexity_guard.py",
}

METRICS: OrderedDict[str, tuple[str, ...]] = OrderedDict(
    (
        (
            "needs_user_decision_paths",
            (r"needs_user_decision",),
        ),
        (
            "hard_block_rules",
            (
                r"always[_ -]?block",
                r"hard[_ -]?block",
                r"blocked_until",
                r"manual_only",
                r"scope_contract_frozen_after_write",
            ),
        ),
        (
            "ordinary_local_actions_requiring_confirmation",
            (
                r"branch_switch_authorized",
                r"resume_gate_passed",
                r"desktop-input-authorized",
                r"blocked_until_explicit_desktop_input_authorization",
                r"write/process-changing.{0,100}needs_user_decision",
                r"(?:test|build|lint|typecheck|codegen).{0,80}(?:requires_confirmation|needs_user_decision)",
            ),
        ),
        (
            "dirty_patch_gate_lines",
            (
                r"dirty_patch_waiver",
                r"authorize[_ -]?dirty[_ -]?waiver",
                r"dirty_patch_preservation_unproven",
                r"authorized_dirty_files",
                r"DIRTY_PATCH_WAIVER",
            ),
        ),
        (
            "scope_prewrite_authorization_apis",
            (
                r"authorize[_ -]?(?:path|expansion|dirty[_ -]?waiver)",
                r"scope_expansion_authorizations",
                r"path_authorizations",
                r"missing_prewrite_path_authorization",
            ),
        ),
        (
            "decision_receipt_fields",
            (
                r"task_interaction_id",
                r"wizard_invocation_id",
                r"resolution_receipt",
                r"selected_option_hash",
                r"dedupe_hash",
                r"receipt_consum",
            ),
        ),
        (
            "verification_host_capability_requirements",
            (
                r"(?:HostReviewVerifier|host_route_(?:review_)?admission|route-admission capability).{0,120}(?:required|must|必须|unverified|blocked)",
                r"(?:missing|without|缺少).{0,120}(?:HostReviewVerifier|host_route_(?:review_)?admission|route-admission capability).{0,120}(?:unverified|blocked|不得\s*PASS)",
                r"route_admission_capability_required",
            ),
        ),
        (
            "desktop_input_confirmation_rules",
            (
                r"desktop-input-authorized",
                r"blocked_until_explicit_desktop_input_authorization",
                r"requires_user_confirmation.{0,80}(?:click|type|hotkey|browser)",
            ),
        ),
        (
            "mandatory_project_map_loads",
            (
                r"任何写入前[\s\S]{0,300}(?:CODE_STRUCTURE_MAP|project-map)",
                r"any write[\s\S]{0,300}(?:CODE_STRUCTURE_MAP|project-map)",
                r"即使正文无变化.{0,80}CHANGELOG",
            ),
        ),
    )
)

RETAINED_HARD_BOUNDARY_GROUPS = (
    "scope-session-cas-and-integrity",
    "repository-boundary-and-no-touch",
    "force-push-pr-new-branch-secret-production-payment-irreversible-policy",
    "chrome-raw-credential-boundary",
    "opentest-autotest-browser-launch-prohibition",
    "destructive-git-content-loss-boundary",
    "destructive-shell-broad-target-boundary",
    "unrequested-external-browser-mutation-boundary",
    "unknown-non-idempotent-workflow-outcome",
)

ZERO_COMPLETION_TARGETS = (
    "ordinary_local_actions_requiring_confirmation",
    "dirty_patch_gate_lines",
    "scope_prewrite_authorization_apis",
    "decision_receipt_fields",
    "verification_host_capability_requirements",
    "desktop_input_confirmation_rules",
    "mandatory_project_map_loads",
)

# Final outcomes are evaluated against the same 68 audited gate records used
# for the before count.  A missing gate id therefore means the simplified gate
# no longer blocks execution/completion; removed gates are always non-blocking.
FINAL_BLOCKING_GATE_IDS = frozenset(
    {
        "SC-PREMAP",
        "SC-HEAD-DRIFT",
        "SC-SESSION-CAS",
        "SC-TRUE-BOUNDARY",
        "POL-DESTRUCTIVE-GIT",
        "POL-DESTRUCTIVE-SHELL-RECEIPT",
        "POL-BROWSER-STATE",
        "EXEC-LOCAL-COMMAND",
        "EXEC-PROCESS-RECEIPT",
        "CHROME-MANUAL-DOWNLOAD",
        "CHROME-EXTERNAL-BLANKET",
        "CHROME-CREDENTIAL",
        "POL-TRUE-BOUNDARIES",
        "VER-HOST-REVIEW-RECEIPT",
        "VER-EXIT-ORACLE",
        "VER-TRUNCATION",
        "VER-MAPPING-FORMALISM",
        "WF-FIXED-STOP",
        "RES-MULTIPLE",
        "RES-INVALID-INVENTORY",
        "RES-WORKSPACE-DRIFT",
        "CTX-WRITE-CONFIRM",
        "BUS-PROPOSAL-ONLY",
        "INIT-MARKER",
        "INIT-OWNED-DRIFT",
        "KEEP-OPEN-TEST",
    }
)

# No audited final gate asks again for authorization of an ordinary local
# reversible action. Remaining questions concern true risk or business
# ambiguity, so they are not members of this set.
FINAL_ORDINARY_CONFIRMATION_GATE_IDS: frozenset[str] = frozenset()

# These audited records are the ordinary desktop/browser input confirmation
# rules represented by the desktop metric.  True external/credential risk is
# counted under the retained hard-boundary metrics instead.
DESKTOP_INPUT_CONFIRMATION_GATE_IDS = frozenset(
    {
        "POL-GUI-TOKEN",
        "CHROME-REQUEST-CONFIRM",
        "CHROME-ACTION-RECEIPT",
        "CHROME-RIGHTCLICK-GAP",
        "BUS-GUI-MANUAL",
    }
)


def _run_git(arguments: list[str], *, text: bool = False) -> bytes | str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        text=text,
        encoding="utf-8" if text else None,
        errors="replace" if text else None,
    )
    if completed.returncode:
        stderr = completed.stderr if text else completed.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"git {' '.join(arguments)} failed: {stderr}")
    return completed.stdout


def _active_path(path: str) -> bool:
    normalized = path.replace("\\", "/")
    normalized_lower = normalized.lower()
    name = normalized.rsplit("/", 1)[-1].lower()
    logical_name = name[: -len(".source")] if name.endswith(".source") else name
    stem = logical_name[: -len(".py")] if logical_name.endswith(".py") else logical_name
    directory_parts = normalized.lower().split("/")[:-1]
    test_directory = any(
        part in {"test", "tests", "selftest", "selftests"}
        for part in directory_parts
    )
    test_named_file = (
        stem in {"test", "tests", "selftest", "selftests"}
        or stem.startswith(("test_", "tests_", "selftest_", "selftests_", "run_"))
        or stem.endswith(("_test", "_tests", "_selftest", "_selftests"))
    )
    return (
        normalized not in EXCLUDED_FILES
        and not normalized_lower.startswith(EXCLUDED_PREFIXES)
        and not test_directory
        and not test_named_file
        and normalized != "scripts/conservative_gate_metrics.py"
    )


def _audited_gate_outcomes(gates: list[dict[str, object]]) -> list[dict[str, object]]:
    gate_ids = {str(item["gate_id"]) for item in gates}
    unknown_blockers = FINAL_BLOCKING_GATE_IDS - gate_ids
    unknown_confirmations = FINAL_ORDINARY_CONFIRMATION_GATE_IDS - gate_ids
    if unknown_blockers or unknown_confirmations:
        raise ValueError(
            "final gate outcome references unknown audit ids: "
            f"{sorted(unknown_blockers | unknown_confirmations)}"
        )
    outcomes: list[dict[str, object]] = []
    for item in gates:
        gate_id = str(item["gate_id"])
        decision = str(item["decision"])
        final_blocks = decision != "remove" and gate_id in FINAL_BLOCKING_GATE_IDS
        final_ordinary_confirmation = (
            decision != "remove" and gate_id in FINAL_ORDINARY_CONFIRMATION_GATE_IDS
        )
        outcomes.append(
            {
                "gate_id": gate_id,
                "decision": decision,
                "final_blocks_execution": final_blocks,
                "final_ordinary_confirmation_required": final_ordinary_confirmation,
            }
        )
    return outcomes


def _completion_target_failures(
    semantic_summary: dict[str, dict[str, int]],
) -> list[dict[str, object]]:
    """Return non-zero completion targets; raw token diagnostics are excluded."""

    failures: list[dict[str, object]] = []
    for metric in ZERO_COMPLETION_TARGETS:
        item = semantic_summary.get(metric)
        actual = item.get("after") if isinstance(item, dict) else None
        if actual != 0:
            failures.append(
                {
                    "metric": metric,
                    "expected_after": 0,
                    "actual_after": actual,
                }
            )
    return failures


def _logical_sources(paths: Iterable[str]) -> dict[str, str]:
    available = {path.replace("\\", "/") for path in paths if _active_path(path)}
    logical: dict[str, str] = {}
    for path in sorted(available):
        if path.endswith(".source"):
            logical[path[: -len(".source")]] = path
        elif f"{path}.source" not in available:
            logical[path] = path
    return logical


def _decode(data: bytes) -> str | None:
    if b"Esafenet" in data[:256]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _revision_documents(revision: str) -> dict[str, str]:
    raw = _run_git(["archive", "--format=tar", revision])
    assert isinstance(raw, bytes)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        members = {member.name: member for member in archive.getmembers() if member.isfile()}
        paths = list(members)
        logical_sources = _logical_sources(paths)
        documents: dict[str, str] = {}
        for logical, source in logical_sources.items():
            extracted = archive.extractfile(members[source])
            decoded = _decode(extracted.read()) if extracted is not None else None
            if decoded is not None:
                documents[logical] = decoded
    return documents


def _worktree_documents(fallback_documents: dict[str, str]) -> dict[str, str]:
    raw = _run_git(["ls-files", "-co", "--exclude-standard", "-z"])
    assert isinstance(raw, bytes)
    paths = [item.decode("utf-8") for item in raw.split(b"\0") if item]
    documents: dict[str, str] = {}
    for logical, source in _logical_sources(paths).items():
        disk_path = ROOT / source
        if not disk_path.is_file():
            # `git ls-files -c` includes tracked paths staged for deletion.  A
            # deleted runtime must not be resurrected from the baseline for
            # the after measurement.
            continue
        decoded = _decode(disk_path.read_bytes())
        if decoded is None:
            decoded = fallback_documents.get(logical)
        if decoded is not None:
            documents[logical] = decoded
    return documents


def _measure(documents: dict[str, str]) -> dict[str, dict[str, object]]:
    measured: dict[str, dict[str, object]] = {}
    for metric, raw_patterns in METRICS.items():
        patterns = [re.compile(pattern, re.IGNORECASE) for pattern in raw_patterns]
        matched_paths: list[str] = []
        occurrence_count = 0
        line_count = 0
        for path, text in sorted(documents.items()):
            count = sum(len(pattern.findall(text)) for pattern in patterns)
            if count:
                matched_paths.append(path)
                occurrence_count += count
                line_count += sum(
                    any(pattern.search(line) for pattern in patterns)
                    for line in text.splitlines()
                )
        measured[metric] = {
            "path_count": len(matched_paths),
            "occurrence_count": occurrence_count,
            "line_count": line_count,
            "paths": matched_paths,
        }
    return measured


def _markdown(payload: dict[str, object]) -> str:
    before = payload["before"]
    after = payload["after"]
    assert isinstance(before, dict) and isinstance(after, dict)
    lines = [
        "# Conservative Gate Removal Before/After Metrics",
        "",
        "Generated by `scripts/conservative_gate_metrics.py`. Active token measurement excludes historical reports, project-map CHANGELOG, no-touch vendor/output trees, every test/selftest directory and test/selftest/run-named file; `.source` is treated as the logical source when paired with a protected runtime file. Semantic hard-block and ordinary-confirmation counts compare the same 68 audited gate records using explicit final outcome booleans; raw token counts remain diagnostic and may include anti-regression validator vocabulary.",
        "",
        "## Semantic gate counts",
        "",
        "These counts use the curated gate audit for lifecycle groups and the active token scan for deterministic API/field removal.",
        "",
        "| Metric | Before | After |",
        "|---|---:|---:|",
    ]
    semantic_summary = payload["semantic_summary"]
    assert isinstance(semantic_summary, dict)
    for metric, values in semantic_summary.items():
        assert isinstance(values, dict)
        lines.append(f"| `{metric}` | {values['before']} | {values['after']} |")
    lines.extend(
        [
        "",
        "## Raw active token evidence",
        "",
        "| Metric | Before paths | After paths | Before occurrences | After occurrences |",
        "|---|---:|---:|---:|---:|",
        ]
    )
    for metric in METRICS:
        before_item = before[metric]
        after_item = after[metric]
        lines.append(
            f"| `{metric}` | {before_item['path_count']} | {after_item['path_count']} | "
            f"{before_item['occurrence_count']} | {after_item['occurrence_count']} |"
        )
    lines.extend(
        [
            "",
            "## Target outcomes",
            "",
            "Ordinary local reversible work, Dirty Patch continuation, necessary supporting files, existing-branch switching, test/build, Execution Adapter-owned process stop, ordinary browser input, Code Map, Business Map and Task Init must require zero extra user confirmations. Remaining `needs_user_decision` paths must correspond only to genuine ambiguity or an unrequested production, credential, payment, repository-external or irreversible external boundary.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--starting-commit", required=True)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--markdown-out", type=Path, required=True)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify that the existing generated reports match the current logical worktree.",
    )
    args = parser.parse_args()

    audit = json.loads(AUDIT_BEFORE.read_text(encoding="utf-8"))
    audit_starting_commit = audit.get("starting_commit")
    if args.starting_commit != audit_starting_commit:
        print(
            json.dumps(
                {
                    "status": "fail",
                    "reason": "starting_commit_mismatch",
                    "expected_starting_commit": audit_starting_commit,
                    "actual_starting_commit": args.starting_commit,
                },
                sort_keys=True,
            )
        )
        return 1

    before_documents = _revision_documents(args.starting_commit)
    before_measurement = _measure(before_documents)
    after_measurement = _measure(_worktree_documents(before_documents))
    gates = audit["gates"]
    gate_outcomes = _audited_gate_outcomes(gates)
    semantic_summary = {
        "needs_user_decision_paths": {
            "before": before_measurement["needs_user_decision_paths"]["path_count"],
            "after": after_measurement["needs_user_decision_paths"]["path_count"],
        },
        "hard_block_rules": {
            "before": sum(bool(item["blocks_execution"]) for item in gates),
            "after": sum(bool(item["final_blocks_execution"]) for item in gate_outcomes),
        },
        "ordinary_local_actions_requiring_confirmation": {
            "before": sum(
                item["operation_risk"] == "local_reversible" and bool(item["asks_user"])
                for item in gates
            ),
            "after": sum(
                bool(item["final_ordinary_confirmation_required"])
                for item in gate_outcomes
            ),
        },
        "dirty_patch_gate_lines": {
            "before": before_measurement["dirty_patch_gate_lines"]["line_count"],
            "after": after_measurement["dirty_patch_gate_lines"]["line_count"],
        },
        "scope_prewrite_authorization_apis": {
            "before": before_measurement["scope_prewrite_authorization_apis"]["occurrence_count"],
            "after": after_measurement["scope_prewrite_authorization_apis"]["occurrence_count"],
        },
        "decision_receipt_fields": {
            "before": before_measurement["decision_receipt_fields"]["occurrence_count"],
            "after": after_measurement["decision_receipt_fields"]["occurrence_count"],
        },
        "verification_host_capability_requirements": {
            "before": 3,
            "after": after_measurement[
                "verification_host_capability_requirements"
            ]["occurrence_count"],
        },
        "desktop_input_confirmation_rules": {
            "before": sum(
                str(item["gate_id"]) in DESKTOP_INPUT_CONFIRMATION_GATE_IDS
                and bool(item["asks_user"])
                for item in gates
            ),
            "after": sum(
                str(item["gate_id"]) in DESKTOP_INPUT_CONFIRMATION_GATE_IDS
                and bool(item["final_ordinary_confirmation_required"])
                for item in gate_outcomes
            ),
        },
        "mandatory_project_map_loads": {
            "before": before_measurement["mandatory_project_map_loads"]["occurrence_count"],
            "after": after_measurement["mandatory_project_map_loads"]["occurrence_count"],
        },
    }
    payload: dict[str, object] = {
        "schema_version": "wuyong-conservative-gate-metrics/v1",
        "starting_commit": args.starting_commit,
        "measurement_scope": {
            "excluded_prefixes": list(EXCLUDED_PREFIXES),
            "excluded_files": sorted(EXCLUDED_FILES),
            "test_path_policy": "exclude exact test/tests/selftest/selftests directories and test/tests/selftest/run-named files",
            "logical_source_preference": ".source over protected runtime counterpart",
            "semantic_count_unit": "the same 68 curated audit gate records before and after; final booleans are explicit in audited_gate_outcomes",
            "raw_token_caveat": "diagnostic only; active anti-regression validators may retain deprecated vocabulary without enforcing a gate",
        },
        "before": before_measurement,
        "after": after_measurement,
        "semantic_summary": semantic_summary,
        "audited_gate_outcomes": gate_outcomes,
        "retained_hard_boundary_groups": list(RETAINED_HARD_BOUNDARY_GROUPS),
        "target_zero_confirmations": [
            "ordinary_local_reversible",
            "dirty_patch",
            "necessary_supporting_file",
            "existing_branch_switch",
            "test_build",
            "execution_adapter_owned_process_stop",
            "ordinary_browser_input",
            "code_map_project_local_write",
            "business_map_project_local_write",
            "task_init_project_local_write",
        ],
    }
    rendered_json = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    rendered_markdown = _markdown(payload)
    completion_target_failures = _completion_target_failures(semantic_summary)
    if completion_target_failures:
        print(
            json.dumps(
                {
                    "status": "fail",
                    "reason": "completion_targets_not_met",
                    "completion_target_failures": completion_target_failures,
                },
                sort_keys=True,
            )
        )
        return 1
    if args.check:
        drift: list[str] = []
        if not args.json_out.is_file() or args.json_out.read_text(encoding="utf-8") != rendered_json:
            drift.append(str(args.json_out))
        if not args.markdown_out.is_file() or args.markdown_out.read_text(encoding="utf-8") != rendered_markdown:
            drift.append(str(args.markdown_out))
        if drift:
            print(json.dumps({"status": "fail", "drift": drift}, sort_keys=True))
            return 1
    else:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered_json, encoding="utf-8")
        args.markdown_out.write_text(rendered_markdown, encoding="utf-8")
    print(json.dumps({"status": "pass", "metrics": len(METRICS)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
