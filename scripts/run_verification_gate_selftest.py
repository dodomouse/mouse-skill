#!/usr/bin/env python3
"""Self-test live verification execution, oracle, and capability boundaries."""

from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import mock

from verification_gate import FINAL_STATUSES, evaluate_verification_gate, trusted_runner
from verification_deployed_copy_check import (
    check_deployed_copy,
    check_live_trust_boundary,
)


PROVENANCE_SCRIPTS = (
    Path(__file__).resolve().parents[1]
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-verification-gate"
    / "scripts"
)
sys.path.insert(0, str(PROVENANCE_SCRIPTS))
import independent_review_provenance as review_provenance  # noqa: E402


COMMAND_ID = "verification-command"
EVIDENCE_ID = "verification-command-output"
ROUTE_CAPABILITY_KEY = "__host_route_admission__"
FOUNDATIONCTL = (
    Path(__file__).resolve().parents[1]
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
    / "foundationctl.py"
)
VERIFICATION_RUNTIME = FOUNDATIONCTL.with_name("verification_runtime.py")
VERIFICATION_MODULE_SELFTEST = (
    PROVENANCE_SCRIPTS / "selftest.py"
)


def load_verification_runtime() -> object:
    runtime_dir = VERIFICATION_RUNTIME.parent
    if str(runtime_dir) not in sys.path:
        sys.path.insert(0, str(runtime_dir))
    name = "wuyong_root_verification_runtime_selftest"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, VERIFICATION_RUNTIME)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load canonical verification runtime")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_verification_module_selftest() -> object:
    name = "wuyong_verification_module_selftest_for_root"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, VERIFICATION_MODULE_SELFTEST)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load Verification Gate module selftest")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def payload_skeleton(root: Path) -> dict:
    return {
        "acceptance_criteria": [
            {
                "id": "criterion-1",
                "criterion": "real verification command passes its oracle",
                "status": "pass",
                "command_ids": [COMMAND_ID],
                "evidence_ids": [EVIDENCE_ID],
            }
        ],
        "command_results": [],
        "evidence": [],
        "actual_changed_files": ["src/feature.py"],
        "claimed_changed_files": ["src/feature.py"],
        "actual_diff_source": "git_scope_session",
        "scope_session_id": "1" * 32,
        "scope_contract_sha256": "2" * 64,
        "task_diff_sha256": "3" * 64,
        "baseline_head_sha": "4" * 40,
        "repository_root": str(root),
        "allowed_paths": [str(root)],
        "expected_write_paths": ["src/feature.py"],
        "no_touch": [],
        "preexisting_dirty_files": [],
        "authorized_dirty_files": [],
        "change_scope_map": [
            {
                "file": "src/feature.py",
                "acceptance_id": "criterion-1",
                "reason": "requested_change",
                "authorization_source": "initial_scope_lock",
            }
        ],
    }


def execute_payload(
    root: Path,
    script: str,
    *,
    oracle: dict | None = None,
) -> tuple[dict, dict[str, object]]:
    root.mkdir(parents=True, exist_ok=True)
    candidate = payload_skeleton(root)
    candidate["primary_goal"] = "test repository verification"
    route_engine = load_verification_runtime()._load_route_engine()
    projection = route_engine._independent_review_requirement(
        "bugfix",
        candidate["primary_goal"],
    )
    candidate["independent_review_required"] = projection["required"]
    candidate["independent_review_admission"] = deepcopy(projection)
    candidate["route_review_admission_enforced"] = True
    gate_core = sys.modules[evaluate_verification_gate.__module__]
    route_capability = gate_core._issue_route_review_admission_capability(
        candidate,
        projection,
    )
    run = trusted_runner.run_trusted_command(
        verification_context_sha256_value=gate_core._verification_context_sha256(
            candidate
        ),
        command_id=COMMAND_ID,
        command=[sys.executable, "-c", script],
        cwd=root,
        evidence_root=root / "runner-evidence",
        evidence_id=EVIDENCE_ID,
        oracle=oracle,
        timeout_seconds=10,
    )
    candidate["command_results"] = [run.command_result]
    candidate["evidence"] = [run.evidence]
    return candidate, {
        COMMAND_ID: run.capability,
        ROUTE_CAPABILITY_KEY: route_capability,
    }


def decision(payload: dict, capabilities: dict[str, object] | None = None) -> str:
    capability_map = dict(capabilities or {})
    route_capability = capability_map.pop(ROUTE_CAPABILITY_KEY, None)
    return evaluate_verification_gate(
        payload,
        trusted_capabilities=capability_map,
        route_review_admission_capability=route_capability,
    )["completion_decision"]


def execute_route_bound_payload(
    root: Path,
    projection: dict,
) -> tuple[dict, dict[str, object], object]:
    root.mkdir(parents=True, exist_ok=True)
    candidate = payload_skeleton(root)
    candidate["independent_review_required"] = projection["required"]
    candidate["independent_review_admission"] = deepcopy(projection)
    candidate["route_review_admission_enforced"] = True
    gate_core = sys.modules[evaluate_verification_gate.__module__]
    route_capability = gate_core._issue_route_review_admission_capability(
        candidate,
        projection,
    )
    context_sha256 = gate_core._verification_context_sha256(candidate)
    run = trusted_runner.run_trusted_command(
        verification_context_sha256_value=context_sha256,
        command_id=COMMAND_ID,
        command=[sys.executable, "-c", "print('VERIFIED')"],
        cwd=root,
        evidence_root=root / "runner-evidence",
        evidence_id=EVIDENCE_ID,
        oracle={"type": "output_contains", "all": ["VERIFIED"]},
        timeout_seconds=10,
    )
    candidate["command_results"] = [run.command_result]
    candidate["evidence"] = [run.evidence]
    return candidate, {COMMAND_ID: run.capability}, route_capability


def contract(root: Path, *, marker: str = "VERIFIED") -> dict:
    script_path = root / "verification_fixture.py"
    script_path.write_text(
        "import sys\nprint(sys.argv[1] if len(sys.argv) > 1 else 'VERIFIED')\n",
        encoding="utf-8",
    )
    return {
        "acceptance_criteria": [
            {
                "id": "criterion-1",
                "criterion": "production verification entry passes",
                "status": "pass",
                "command_ids": [COMMAND_ID],
                "evidence_ids": [EVIDENCE_ID],
            }
        ],
        "commands": [
            {
                "id": COMMAND_ID,
                "argv": [sys.executable, str(script_path), marker],
                "evidence_id": EVIDENCE_ID,
                "oracle": {"type": "output_contains", "all": [marker]},
                "timeout_seconds": 10,
            }
        ],
        "claimed_changed_files": [],
        "allowed_paths": [str(root)],
        "expected_write_paths": [],
        "no_touch": [],
        "authorized_dirty_files": [],
        "change_scope_map": [],
    }


def run_foundationctl(
    contract_path: Path,
    cwd: Path,
    evidence_root: Path | None = None,
    repository_root: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    argv = [
        sys.executable,
        str(FOUNDATIONCTL),
        "verification",
        "run-and-evaluate",
        "--contract",
        str(contract_path),
        "--repository-root",
        str(repository_root or cwd),
        "--cwd",
        str(cwd),
        "--format",
        "json",
    ]
    if evidence_root is not None:
        argv.extend(
            [
                "--artifact-root",
                str(evidence_root.parent),
                "--evidence-root",
                str(evidence_root),
            ]
        )
    return subprocess.run(argv, check=False, capture_output=True, text=True)


def main() -> int:
    problems: list[str] = []
    if FINAL_STATUSES != {
        "pass", "partial", "blocked", "unverified", "waived_by_user"
    }:
        problems.append("final status vocabulary drifted")
    if hasattr(trusted_runner, "issue_trusted_command_receipt"):
        problems.append("public arbitrary-field issuer must not exist")
    if hasattr(trusted_runner, "AUTHORITY_KEY_ENV"):
        problems.append("environment-selected authority key must not exist")

    review_result = {"status": "pass", "findings": []}
    git_diff_sha256 = "a" * 64
    task_diff_sha256 = "b" * 64
    scope_session_id = "scope-session-0001"
    changed_files = ["src/feature.py"]
    provenance_candidate = {
        "schema_version": review_provenance.PROVENANCE_SCHEMA_VERSION,
        "reviewer_identity": {
            "id": "agent-reviewer-02",
            "source": "host_agent_adapter",
        },
        "implementer_identity": {
            "id": "agent-implementer-01",
            "source": "host_agent_adapter",
        },
        "fresh_minimal_context": {
            "source": "verification_gate_review_bundle",
            "context_sha256": review_provenance.fresh_minimal_context_sha256(
                git_diff_sha256=git_diff_sha256,
                task_diff_sha256=task_diff_sha256,
                scope_session_id=scope_session_id,
                included_files=changed_files,
            ),
            "included_files": changed_files,
            "full_history_loaded": False,
            "raw_evidence_loaded_by_link_only": True,
        },
        "fixed_diff": {
            "source": "fixed_git_diff",
            "git_diff_sha256": git_diff_sha256,
            "task_diff_sha256": task_diff_sha256,
            "scope_session_id": scope_session_id,
        },
        "review_evidence": {
            "evidence_id": "review-evidence-01",
            "reference": "reviews/review-evidence-01.json",
            "owner_id": "agent-reviewer-02",
            "owner_source": "host_agent_adapter",
            "review_result_sha256": review_provenance.review_result_sha256(review_result),
            "artifact_sha256": "f" * 64,
            "status": "pass",
        },
    }

    def validate_review_provenance(candidate: object, *, required: bool = True) -> dict:
        return review_provenance.validate_serialized_independent_review_provenance(
            candidate,
            required=required,
            expected_git_diff_sha256=git_diff_sha256,
            expected_task_diff_sha256=task_diff_sha256,
            expected_scope_session_id=scope_session_id,
            expected_changed_files=changed_files,
            expected_review_result_sha256=review_provenance.review_result_sha256(
                review_result
            ),
            expected_review_status="pass",
        )

    serialized_positive = validate_review_provenance(provenance_candidate)
    if (
        not serialized_positive.get("schema_valid")
        or serialized_positive.get("status") != "schema_valid_untrusted"
        or serialized_positive.get("authority") != "none"
        or serialized_positive.get("pass_eligible")
    ):
        problems.append("serialized provenance must be schema-valid but untrusted")
    deprecated_serialized = review_provenance.validate_independent_review_provenance(
        provenance_candidate,
        required=True,
        expected_git_diff_sha256=git_diff_sha256,
        expected_task_diff_sha256=task_diff_sha256,
        expected_scope_session_id=scope_session_id,
        expected_changed_files=changed_files,
        expected_review_result_sha256=review_provenance.review_result_sha256(
            review_result
        ),
        expected_review_status="pass",
    )
    if (
        not deprecated_serialized.get("deprecated_untrusted")
        or deprecated_serialized.get("pass_eligible")
    ):
        problems.append("deprecated serialized validator must never grant completion")
    missing_provenance = validate_review_provenance(None)
    if (
        missing_provenance.get("schema_valid") is not False
        or "independent_review_provenance_missing" not in missing_provenance["reasons"]
    ):
        problems.append("required independent review without provenance must fail closed")
    same_identity = deepcopy(provenance_candidate)
    same_identity["reviewer_identity"] = deepcopy(same_identity["implementer_identity"])
    same_identity_result = validate_review_provenance(same_identity)
    if (
        same_identity_result["pass_eligible"]
        or "reviewer_not_independent" not in same_identity_result["reasons"]
    ):
        problems.append("reviewer identity must differ from implementer identity")
    self_reported = deepcopy(provenance_candidate)
    self_reported["relationship"] = "independent"
    self_reported_result = validate_review_provenance(self_reported)
    if (
        self_reported_result["pass_eligible"]
        or "caller_relationship_assertion_forbidden" not in self_reported_result["reasons"]
    ):
        problems.append("caller-reported independent relationship must not pass")
    wrong_owner = deepcopy(provenance_candidate)
    wrong_owner["review_evidence"]["owner_id"] = "agent-other-03"
    wrong_owner_result = validate_review_provenance(wrong_owner)
    if (
        wrong_owner_result["pass_eligible"]
        or "review_evidence_owner_mismatch" not in wrong_owner_result["reasons"]
    ):
        problems.append("review evidence owner must be the reviewer")
    wrong_task_diff = deepcopy(provenance_candidate)
    wrong_task_diff["fixed_diff"]["task_diff_sha256"] = "c" * 64
    wrong_task_diff_result = validate_review_provenance(wrong_task_diff)
    if (
        wrong_task_diff_result["pass_eligible"]
        or "task_diff_sha256_mismatch" not in wrong_task_diff_result["reasons"]
    ):
        problems.append("review provenance must bind the authoritative task diff")
    full_history = deepcopy(provenance_candidate)
    full_history["fresh_minimal_context"]["full_history_loaded"] = True
    full_history_result = validate_review_provenance(full_history)
    if (
        full_history_result["pass_eligible"]
        or "fresh_minimal_context_loaded_full_history" not in full_history_result["reasons"]
    ):
        problems.append("independent review context must be fresh-minimal")

    try:
        review_provenance.create_trusted_independent_review_context(
            provenance_candidate,
            artifact_root=Path.cwd(),
            expected_git_diff_sha256=git_diff_sha256,
            expected_task_diff_sha256=task_diff_sha256,
            expected_scope_session_id=scope_session_id,
            expected_changed_files=changed_files,
            expected_review_result_sha256=review_provenance.review_result_sha256(
                review_result
            ),
            expected_review_status="pass",
        )
    except RuntimeError as exc:
        if str(exc) != "public_context_factory_disabled":
            problems.append("public context factory failed with unexpected reason")
    else:
        problems.append("production public context factory must remain disabled")

    caller_context = review_provenance.validate_trusted_independent_review_context(
        provenance_candidate,
        required=True,
        expected_git_diff_sha256=git_diff_sha256,
        expected_task_diff_sha256=task_diff_sha256,
        expected_scope_session_id=scope_session_id,
        expected_changed_files=changed_files,
        expected_review_result_sha256=review_provenance.review_result_sha256(
            review_result
        ),
        expected_review_status="pass",
        expected_repository_root=Path.cwd().resolve(),
        expected_repository_identity="c" * 64,
        expected_project_slug=Path.cwd().name,
        expected_task_identity=scope_session_id,
        expected_artifact_root=Path.cwd().resolve(),
    )
    if (
        caller_context["pass_eligible"]
        or "trusted_independent_review_context_untrusted"
        not in caller_context["reasons"]
    ):
        problems.append("serialized caller context must not be trusted authority")
    low_risk_context = review_provenance.validate_trusted_independent_review_context(
        None,
        required=False,
        expected_git_diff_sha256="",
        expected_task_diff_sha256="",
        expected_scope_session_id="",
        expected_changed_files=(),
        expected_review_result_sha256="",
        expected_review_status="",
        expected_repository_root=Path.cwd().resolve(),
        expected_repository_identity="",
        expected_project_slug="",
        expected_task_identity="",
        expected_artifact_root=Path.cwd().resolve(),
    )
    if (
        low_risk_context.get("status") != "not_required"
        or low_risk_context.get("pass_eligible") is not True
    ):
        problems.append("low-risk review without host authority must remain not_required")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        baseline, baseline_caps = execute_payload(
            root,
            "print('VERIFIED')",
            oracle={"type": "output_contains", "all": ["VERIFIED"]},
        )
        if decision(baseline, baseline_caps) != "pass":
            problems.append("zero exit plus deterministic oracle pass must pass")
        route_engine = load_verification_runtime()._load_route_engine()
        bound_text = "fix a reproducible bug"
        bound_projection = route_engine._independent_review_requirement(
            "bugfix",
            bound_text,
        )
        route_bound, route_bound_caps, gate_route_capability = (
            execute_route_bound_payload(root / "route-bound", bound_projection)
        )
        route_bound_result = evaluate_verification_gate(
            route_bound,
            trusted_capabilities=route_bound_caps,
            route_review_admission_capability=gate_route_capability,
        )
        if route_bound_result.get("completion_decision") != "pass":
            problems.append("route-bound low-risk capability must permit PASS")
        for label, mutate in (
            (
                "admission_tampered",
                lambda value: value["independent_review_admission"].__setitem__(
                    "primary_route_id", "publish.push"
                ),
            ),
            (
                "enforced_false",
                lambda value: value.__setitem__(
                    "route_review_admission_enforced", False
                ),
            ),
            (
                "enforced_omitted",
                lambda value: value.pop("route_review_admission_enforced", None),
            ),
        ):
            tampered = deepcopy(route_bound)
            mutate(tampered)
            tampered_result = evaluate_verification_gate(
                tampered,
                trusted_capabilities=route_bound_caps,
                route_review_admission_capability=gate_route_capability,
            )
            if (
                tampered_result.get("completion_decision") == "pass"
                or tampered_result.get("route_review_admission", {}).get("status")
                != "missing"
            ):
                problems.append(f"post-signing route tamper must fail: {label}")
        high_projection = route_engine._independent_review_requirement(
            "publish.push",
            bound_text,
        )
        high_payload = payload_skeleton(root / "route-high-binding")
        high_payload["independent_review_required"] = True
        high_payload["independent_review_admission"] = deepcopy(high_projection)
        high_payload["route_review_admission_enforced"] = True
        gate_core = sys.modules[evaluate_verification_gate.__module__]
        high_route_capability = gate_core._issue_route_review_admission_capability(
            high_payload,
            high_projection,
        )
        for label, mutate in (
            (
                "required_false",
                lambda value: value.__setitem__("independent_review_required", False),
            ),
            (
                "required_omitted",
                lambda value: value.pop("independent_review_required", None),
            ),
        ):
            tampered = deepcopy(high_payload)
            mutate(tampered)
            if gate_core._route_review_admission_capability_metadata(
                high_route_capability,
                tampered,
            ) is not None:
                problems.append(
                    f"post-signing high-risk downgrade retained authority: {label}"
                )
        required_scope_bindings = {
            "scope_session_id": ("scope_session_required", "A" * 32),
            "scope_contract_sha256": ("scope_contract_hash_required", "A" * 64),
            "task_diff_sha256": ("task_diff_fingerprint_required", "A" * 64),
            "baseline_head_sha": ("baseline_head_required", "A" * 40),
        }
        for field, (expected_reason, malformed_value) in (
            required_scope_bindings.items()
        ):
            for label, value in (("missing", ""), ("malformed", malformed_value)):
                invalid_binding = deepcopy(baseline)
                invalid_binding[field] = value
                invalid_result = evaluate_verification_gate(
                    invalid_binding,
                    trusted_capabilities=baseline_caps,
                )
                if (
                    invalid_result.get("completion_decision") != "blocked"
                    or invalid_result.get("reason") != expected_reason
                ):
                    problems.append(
                        f"write verification with {label} {field} must block "
                        f"with {expected_reason}"
                    )
        unmapped = deepcopy(baseline)
        unmapped["change_scope_map"] = []
        unmapped_result = evaluate_verification_gate(
            unmapped, trusted_capabilities=baseline_caps
        )
        if (
            unmapped_result.get("completion_decision") != "blocked"
            or unmapped_result.get("reason") != "unmapped_changed_files"
        ):
            problems.append("unmapped Changed File must block pass")
        command_result = baseline["command_results"][0]
        if command_result.get("output_captured") is not True:
            problems.append("complete output must be marked captured")
        if command_result.get("oracle_status") != "pass":
            problems.append("runner must record deterministic oracle pass")
        if "output_checked" in command_result:
            problems.append("false output_checked contract must be removed")

        no_oracle, no_oracle_caps = execute_payload(root / "no-oracle", "print('ok')")
        if decision(no_oracle, no_oracle_caps) != "unverified":
            problems.append("exit zero without an explicit oracle must be unverified")

        wrong_oracle, wrong_caps = execute_payload(
            root / "wrong-oracle",
            "print('WRONG')",
            oracle={"type": "output_contains", "all": ["EXPECTED"]},
        )
        if decision(wrong_oracle, wrong_caps) != "partial":
            problems.append("a failed output oracle must be partial")

        with mock.patch.object(trusted_runner, "MAX_OUTPUT_BYTES", 8):
            truncated, truncated_caps = execute_payload(
                root / "truncated",
                "print('VERIFIED-' * 8)",
                oracle={"type": "output_contains", "all": ["VERIFIED"]},
            )
        if decision(truncated, truncated_caps) != "unverified":
            problems.append("truncated output must never pass")
        truncated_evidence = Path(truncated["evidence"][0]["reference"])
        if truncated_evidence.stat().st_size > 8:
            problems.append(
                "bounded streaming capture must not retain bytes beyond its limit"
            )

        if decision(baseline) != "unverified":
            problems.append("bare evaluate_verification_gate must never pass")
        cli = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("verification_gate.py")),
                "--payload-json",
                json.dumps(baseline),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if cli.returncode != 0 or json.loads(cli.stdout)["completion_decision"] != "unverified":
            problems.append("cross-process JSON Gate CLI must require rerun")

        forged = deepcopy(baseline)
        forged["command_results"][0]["oracle_status"] = "fail"
        with mock.patch.dict(
            os.environ,
            {"WUYONG_VERIFICATION_RECEIPT_AUTHORITY_KEY": "attacker-key"},
        ):
            if decision(forged, baseline_caps) != "blocked":
                problems.append("tampered oracle status must be blocked")

        production_contract = root / "verification.json"
        production_contract.write_text(
            json.dumps(contract(root)), encoding="utf-8"
        )
        production = run_foundationctl(production_contract, root)
        if production.returncode == 0:
            problems.append("omitted Host route admission must not PASS")
        else:
            result = json.loads(production.stdout)
            if (
                result.get("completion_decision") != "unverified"
                or result.get("reason") != "route_review_admission_missing"
            ):
                problems.append("omitted Host route admission must be unverified")
            if result.get("evidence_lifecycle") != "temporary-cleaned":
                problems.append("Direct verification must clean temporary evidence")
            for evidence in result.get("accepted_evidence", []):
                if evidence.get("reference") != "<temporary-evidence-cleaned>":
                    problems.append("cleaned evidence must not expose a stale path")

        false_contract = contract(root)
        false_contract["independent_review_required"] = False
        false_path = root / "verification-false-route.json"
        false_path.write_text(json.dumps(false_contract), encoding="utf-8")
        false_cli = run_foundationctl(false_path, root)
        false_result = json.loads(false_cli.stdout)
        if (
            false_cli.returncode == 0
            or false_result.get("completion_decision") == "pass"
            or false_result.get("reason") != "route_review_admission_missing"
        ):
            problems.append("serialized false must not prove low-risk admission")

        high_risk_contract = contract(root)
        high_risk_contract["independent_review_required"] = True
        high_risk_path = root / "verification-high-risk.json"
        high_risk_path.write_text(
            json.dumps(high_risk_contract), encoding="utf-8"
        )
        high_risk_cli = run_foundationctl(high_risk_path, root)
        high_risk_result = json.loads(high_risk_cli.stdout)
        if (
            high_risk_cli.returncode == 0
            or high_risk_result.get("completion_decision") == "pass"
            or high_risk_result.get("reason") != "route_review_admission_missing"
        ):
            problems.append(
                "pure JSON high-risk verification must fail closed without a host Review capability"
            )

        runtime = load_verification_runtime()
        route_engine = runtime._load_route_engine()
        route_text = "verify an ordinary repository change"
        low_projection = route_engine._independent_review_requirement(
            "bugfix",
            route_text,
        )
        host_low_contract = contract(root)
        host_low_contract["primary_goal"] = route_text
        host_low_contract["independent_review_requirement"] = low_projection
        host_low_path = root / "verification-host-low.json"
        host_low_path.write_text(json.dumps(host_low_contract), encoding="utf-8")
        low_route_capability = route_engine._issue_host_route_admission(
            primary_route_id="bugfix",
            user_text=route_text,
            verification_binding=runtime.host_route_admission_binding(
                host_low_path,
                root,
            ),
        )
        host_low_result = runtime.run_and_evaluate(
            host_low_path,
            root,
            root,
            host_route_admission_capability=low_route_capability,
        )
        if host_low_result.get("completion_decision") != "pass":
            problems.append("Host low-risk route capability must permit PASS")

        upgrade_contract = deepcopy(host_low_contract)
        upgrade_contract["independent_review_required"] = True
        upgrade_path = root / "verification-host-upgrade.json"
        upgrade_path.write_text(json.dumps(upgrade_contract), encoding="utf-8")
        upgrade_route_capability = route_engine._issue_host_route_admission(
            primary_route_id="bugfix",
            user_text=route_text,
            verification_binding=runtime.host_route_admission_binding(
                upgrade_path,
                root,
            ),
        )
        upgrade_result = runtime.run_and_evaluate(
            upgrade_path,
            root,
            root,
            host_route_admission_capability=upgrade_route_capability,
        )
        if (
            upgrade_result.get("completion_decision") == "pass"
            or upgrade_result.get("reason") != "independent_review_required"
            or upgrade_result.get("independent_review_required") is not True
        ):
            problems.append("serialized true must only upgrade Host low-risk admission")

        replay_contract = deepcopy(host_low_contract)
        replay_contract["independent_review_requirement"] = (
            route_engine._independent_review_requirement("publish.push", route_text)
        )
        replay_path = root / "verification-route-replay.json"
        replay_path.write_text(json.dumps(replay_contract), encoding="utf-8")
        replay_route_capability = route_engine._issue_host_route_admission(
            primary_route_id="bugfix",
            user_text=route_text,
            verification_binding=runtime.host_route_admission_binding(
                replay_path,
                root,
            ),
        )
        replay_result = runtime.run_and_evaluate(
            replay_path,
            root,
            root,
            host_route_admission_capability=replay_route_capability,
        )
        if (
            replay_result.get("completion_decision") == "pass"
            or replay_result.get("reason") != "route_review_admission_missing"
            or "serialized_route_projection_primary_route_id_mismatch"
            not in replay_result.get("route_review_admission_validation", {}).get(
                "reasons", []
            )
        ):
            problems.append("primary_route_id capability replay must fail closed")

        omitted_replay_contract = deepcopy(host_low_contract)
        omitted_replay_contract.pop("independent_review_requirement", None)
        omitted_replay_path = root / "verification-route-replay-omitted.json"
        omitted_replay_path.write_text(
            json.dumps(omitted_replay_contract),
            encoding="utf-8",
        )
        omitted_route_capability = route_engine._issue_host_route_admission(
            primary_route_id="bugfix",
            user_text=route_text,
            verification_binding=runtime.host_route_admission_binding(
                omitted_replay_path,
                root,
            ),
        )
        omitted_replay_result = runtime.run_and_evaluate(
            omitted_replay_path,
            root,
            root,
            host_route_admission_capability=omitted_route_capability,
        )
        if (
            omitted_replay_result.get("completion_decision") == "pass"
            or omitted_replay_result.get("reason")
            != "route_review_admission_missing"
            or "serialized_route_projection_missing"
            not in omitted_replay_result.get(
                "route_review_admission_validation", {}
            ).get("reasons", [])
        ):
            problems.append(
                "primary-route replay with omitted projection must fail closed"
            )

        tamper_values = {
            "primary_route_id": "publish.push",
            "policy_schema_version": "wuyong-independent-review-policy/v0",
            "policy_sha256": "0" * 64,
            "matched_trigger_ids": ["security"],
            "normalization_sources": ["tampered_source"],
            "instruction_sha256": "0" * 64,
        }
        for field, tampered_value in tamper_values.items():
            tampered_contract = deepcopy(host_low_contract)
            tampered_contract["independent_review_requirement"][field] = tampered_value
            tampered_path = root / f"verification-route-tamper-{field}.json"
            tampered_path.write_text(
                json.dumps(tampered_contract),
                encoding="utf-8",
            )
            tampered_capability = route_engine._issue_host_route_admission(
                primary_route_id="bugfix",
                user_text=route_text,
                verification_binding=runtime.host_route_admission_binding(
                    tampered_path,
                    root,
                ),
            )
            tampered_result = runtime.run_and_evaluate(
                tampered_path,
                root,
                root,
                host_route_admission_capability=tampered_capability,
            )
            expected_reason = f"serialized_route_projection_{field}_mismatch"
            if (
                tampered_result.get("completion_decision") == "pass"
                or expected_reason
                not in tampered_result.get(
                    "route_review_admission_validation", {}
                ).get("reasons", [])
            ):
                problems.append(f"serialized route {field} tamper must fail closed")

        cross_task_capability = route_engine._issue_host_route_admission(
            primary_route_id="bugfix",
            user_text=route_text,
            verification_binding=runtime.host_route_admission_binding(
                host_low_path,
                root,
            ),
        )
        cross_task_contract = deepcopy(host_low_contract)
        cross_task_contract["acceptance_criteria"][0]["criterion"] = (
            "different verification task with the same route projection"
        )
        cross_task_path = root / "verification-route-cross-task.json"
        cross_task_path.write_text(json.dumps(cross_task_contract), encoding="utf-8")
        cross_task_result = runtime.run_and_evaluate(
            cross_task_path,
            root,
            root,
            host_route_admission_capability=cross_task_capability,
        )
        if (
            cross_task_result.get("completion_decision") == "pass"
            or cross_task_result.get("reason") != "route_review_admission_missing"
        ):
            problems.append("same-projection cross-task route replay must fail closed")
        consumed_replay_result = runtime.run_and_evaluate(
            host_low_path,
            root,
            root,
            host_route_admission_capability=cross_task_capability,
        )
        if consumed_replay_result.get("completion_decision") == "pass":
            problems.append("failed route replay must still consume its nonce")

        module_selftest = load_verification_module_selftest()
        if module_selftest.test_canonical_runtime_host_review() != 12:
            problems.append("Host high-risk Review integration must PASS")

        missing_root = subprocess.run(
            [
                sys.executable,
                str(FOUNDATIONCTL),
                "verification",
                "run-and-evaluate",
                "--contract",
                str(production_contract),
                "--cwd",
                str(root),
                "--format",
                "json",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if (
            missing_root.returncode == 0
            or "--repository-root" not in missing_root.stderr
        ):
            problems.append("repository_root must be a mandatory host argument")

        persistent = root / "codex_artifact" / "persistent-evidence"
        retained = run_foundationctl(production_contract, root, persistent)
        if retained.returncode == 0:
            problems.append("persistent JSON execution must also require Host admission")
        else:
            retained_result = json.loads(retained.stdout)
            references = [
                Path(item["reference"])
                for item in retained_result.get("accepted_evidence", [])
            ]
            if (
                retained_result.get("completion_decision") != "unverified"
                or retained_result.get("evidence_lifecycle") != "retained"
                or not references
                or not all(path.is_file() for path in references)
            ):
                problems.append("explicit evidence root must retain verified evidence")

        injected = contract(root)
        injected["command_results"] = [{"returncode": 0, "oracle_status": "pass"}]
        injected_path = root / "injected.json"
        injected_path.write_text(json.dumps(injected), encoding="utf-8")
        injected_run = run_foundationctl(injected_path, root)
        if injected_run.returncode == 0:
            problems.append("caller-supplied results must be rejected")

        escaped = run_foundationctl(
            production_contract,
            root.parent,
            repository_root=root,
        )
        if (
            escaped.returncode == 0
            or json.loads(escaped.stdout).get("completion_decision") != "blocked"
        ):
            problems.append("cwd outside repository_root must be blocked")

        blocked_commands = {
            "shell": ["cmd", "/c", "echo", "VERIFIED"],
            "inline interpreter": [sys.executable, "-c", "print('VERIFIED')"],
            "git write": ["git", "commit", "-m", "not-authorized"],
            "publish": ["npm", "publish"],
            "production": ["kubectl", "apply", "-f", "deployment.yaml"],
            "credential": ["aws", "configure"],
            "system configuration": [
                "powershell",
                "-Command",
                "Set-Item x y",
            ],
            "npx meta execution": ["npx", "node", "-e", "print('x')"],
            "npm meta execution": [
                "npm",
                "exec",
                "--",
                "sh",
                "-c",
                "echo x",
            ],
            "cargo run": ["cargo", "run", "--bin", "dangerous"],
            "dotnet run": ["dotnet", "run"],
            "external executable": [
                str(root.parent / "npm.cmd"),
                "run",
                "verify",
            ],
            "cmake shell meta execution": [
                "cmake",
                "-E",
                "env",
                "sh",
                "-c",
                "echo x",
            ],
            "cmake destructive meta execution": [
                "cmake",
                "-E",
                "remove_directory",
                "build",
            ],
            "git external diff": ["git", "diff", "--ext-diff"],
            "git textconv": ["git", "diff", "--textconv"],
        }
        for label, argv in blocked_commands.items():
            blocked_contract = contract(root)
            blocked_contract["commands"][0]["argv"] = argv
            blocked_path = root / f"blocked-{label.replace(' ', '-')}.json"
            blocked_path.write_text(
                json.dumps(blocked_contract), encoding="utf-8"
            )
            blocked_run = run_foundationctl(blocked_path, root)
            blocked_result = json.loads(blocked_run.stdout)
            if (
                blocked_run.returncode == 0
                or blocked_result.get("completion_decision") != "blocked"
            ):
                problems.append(
                    f"{label} command must be blocked before execution"
                )

        outside_script = root.parent / "verification_outside.py"
        outside_script.write_text("print('VERIFIED')\n", encoding="utf-8")
        outside_contract = contract(root)
        outside_contract["commands"][0]["argv"] = [
            sys.executable,
            str(outside_script),
        ]
        outside_path = root / "outside-script.json"
        outside_path.write_text(json.dumps(outside_contract), encoding="utf-8")
        outside_run = run_foundationctl(outside_path, root)
        if json.loads(outside_run.stdout).get("completion_decision") != "blocked":
            problems.append("verification script outside repository_root must be blocked")

        problems.extend(
            check_live_trust_boundary(
                root,
                baseline,
                baseline_caps,
                execute_payload,
                decision,
            )
        )
        problems.extend(check_deployed_copy(FOUNDATIONCTL.parent, root))

    encoding_check = subprocess.run(
        [sys.executable, "scripts/verification_output_encoding_check.py"],
        cwd=FOUNDATIONCTL.parents[5],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if encoding_check.returncode != 0:
        problems.append(f"verification output encoding check failed: {encoding_check.stdout} {encoding_check.stderr}")

    if problems:
        print("Verification Gate selftest: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Verification Gate selftest: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
