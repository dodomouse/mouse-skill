"""Checks that the Verification production entry works from a copied runtime."""

from __future__ import annotations

from copy import deepcopy
import json
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from unittest import mock

from verification_gate import trusted_runner


def run_with_host_admission(
    deployed: Path,
    contract_path: Path,
    repository_root: Path,
    cwd: Path,
    *,
    evidence_root: Path | None = None,
    artifact_root: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the copied runtime with a same-process Host route capability."""

    driver = """
import json
from pathlib import Path
import sys
import tempfile

deployed = Path(sys.argv[1])
contract_path = Path(sys.argv[2])
repository_root = Path(sys.argv[3])
cwd = Path(sys.argv[4])
artifact_value = sys.argv[5]
evidence_value = sys.argv[6]
sys.path.insert(0, str(deployed))
import verification_runtime as runtime

contract = json.loads(contract_path.read_text(encoding="utf-8"))
goal = str(contract.get("primary_goal") or "deployed verification")
contract["primary_goal"] = goal
route_engine = runtime._load_route_engine()
contract["independent_review_requirement"] = (
    route_engine._independent_review_requirement("bugfix", goal)
)
temporary = tempfile.NamedTemporaryFile(
    mode="w",
    encoding="utf-8",
    suffix=".json",
    delete=False,
)
try:
    with temporary:
        json.dump(contract, temporary)
    host_capability = route_engine._issue_host_route_admission(
        primary_route_id="bugfix",
        user_text=goal,
        verification_binding=runtime.host_route_admission_binding(
            Path(temporary.name),
            repository_root,
        ),
    )
    result = runtime.run_and_evaluate(
        Path(temporary.name),
        repository_root,
        cwd,
        evidence_root=Path(evidence_value) if evidence_value else None,
        artifact_root=Path(artifact_value) if artifact_value else None,
        host_route_admission_capability=host_capability,
    )
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result.get("completion_decision") == "pass" else 2)
finally:
    Path(temporary.name).unlink(missing_ok=True)
"""
    return subprocess.run(
        [
            sys.executable,
            "-c",
            driver,
            str(deployed),
            str(contract_path),
            str(repository_root),
            str(cwd),
            str(artifact_root) if artifact_root is not None else "",
            str(evidence_root) if evidence_root is not None else "",
        ],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def check_live_trust_boundary(
    root: Path,
    baseline: dict,
    capabilities: dict[str, object],
    execute_payload,
    decision,
) -> list[str]:
    """Keep the negative capability and evidence tests near deployment tests."""

    problems: list[str] = []
    forged = deepcopy(baseline)
    forged["command_results"][0]["trusted_receipt"] = {
        "path": str(root / "forged.json"),
        "sha256": "0" * 64,
    }
    if decision(forged, capabilities) != "blocked":
        problems.append("serialized trusted receipt must be blocked")

    tampered_returncode = deepcopy(baseline)
    tampered_returncode["command_results"][0]["returncode"] = 1
    if decision(tampered_returncode, capabilities) != "blocked":
        problems.append("tampered returncode must be blocked")

    tampered_command = deepcopy(baseline)
    tampered_command["command_results"][0]["command"] = [
        sys.executable,
        "-c",
        "print('not executed')",
    ]
    if decision(tampered_command, capabilities) != "blocked":
        problems.append("tampered command must be blocked")

    replay = deepcopy(baseline)
    replay["acceptance_criteria"][0]["criterion"] = "different acceptance"
    if decision(replay, capabilities) != "blocked":
        problems.append("capability replay into another context must be blocked")

    forged_waiver = deepcopy(baseline)
    forged_waiver["preexisting_dirty_files"] = ["src/feature.py"]
    forged_waiver["preexisting_ignored_files"] = ["src/feature.py"]
    forged_waiver["current_file_fingerprints"] = {
        "src/feature.py": "6" * 64,
    }
    forged_waiver["dirty_patch_waivers"] = [
        {
            "file": "src/feature.py",
            "acceptance_id": "criterion-1",
            "authorization_reference": "caller-forged",
            "decision": "accept_current_content_as_authoritative",
            "baseline_fingerprint": "5" * 64,
            "current_fingerprint": "6" * 64,
            "task_diff_sha256": forged_waiver["task_diff_sha256"],
            "authorized_at": "2026-07-27T00:00:00Z",
        }
    ]
    if decision(forged_waiver, capabilities) != "blocked":
        problems.append(
            "caller-forged dirty patch waiver must be blocked, not upgraded"
        )

    gate_evaluate = decision.__globals__.get("evaluate_verification_gate")
    gate_globals = getattr(gate_evaluate, "__globals__", {})
    context_hash = gate_globals.get("_verification_context_sha256")
    issue_scope_capability = gate_globals.get(
        "_issue_live_scope_audit_capability"
    )
    issue_route_capability = gate_globals.get(
        "_issue_route_review_admission_capability"
    )
    gate_scope_guard = gate_globals.get("scope_guard")
    if (
        not callable(context_hash)
        or not callable(issue_scope_capability)
        or not callable(issue_route_capability)
        or gate_scope_guard is None
    ):
        problems.append("dirty patch waiver verification context helper is unavailable")
    else:
        waived = deepcopy(baseline)
        waived["command_results"] = []
        waived["evidence"] = []
        waived["preexisting_dirty_files"] = ["src/feature.py"]
        waived["authorized_dirty_files"] = ["src/feature.py"]
        waived["authorized_dirty_file_reason"] = {
            "src/feature.py": "user accepted current content",
        }
        waived["change_scope_map"][0][
            "authorization_source"
        ] = "explicit_user_scope"
        waived["dirty_patch_preservation"] = {"src/feature.py": False}
        waived["current_file_fingerprints"] = {
            "src/feature.py": "6" * 64,
        }
        waived["dirty_patch_waivers"] = [
            {
                "file": "src/feature.py",
                "acceptance_id": "criterion-1",
                "authorization_reference": "user-confirmed-current-content",
                "decision": "accept_current_content_as_authoritative",
                "baseline_fingerprint": "5" * 64,
                "current_fingerprint": "6" * 64,
                "task_diff_sha256": waived["task_diff_sha256"],
                "authorized_at": "2026-07-27T00:00:00Z",
            }
        ]
        waived_route_capability = issue_route_capability(
            waived,
            waived["independent_review_admission"],
        )
        waiver_command_id = baseline["command_results"][0]["id"]
        waiver_run = trusted_runner.run_trusted_command(
            verification_context_sha256_value=context_hash(waived),
            command_id=waiver_command_id,
            command=baseline["command_results"][0]["command"],
            cwd=root,
            evidence_root=root / "waiver-evidence",
            evidence_id=baseline["evidence"][0]["id"],
            oracle={"type": "output_contains", "all": ["VERIFIED"]},
            timeout_seconds=10,
        )
        waived["command_results"] = [waiver_run.command_result]
        waived["evidence"] = [waiver_run.evidence]
        live_audit = {
            "status": "in_scope",
            "scope_session_id": waived["scope_session_id"],
            "scope_contract_sha256": waived["scope_contract_sha256"],
            "actual_changed_files": ["src/feature.py"],
            "scope_audit_dirty_patch_waivers": deepcopy(
                waived["dirty_patch_waivers"]
            ),
            "actual_diff": {
                "current_file_states": {
                    "src/feature.py": {
                        "fingerprint": waived[
                            "current_file_fingerprints"
                        ]["src/feature.py"],
                    }
                }
            },
        }
        live_scope_capability = issue_scope_capability(live_audit, waived)
        in_scope = {
            "status": "in_scope",
            "actual_changed_files": ["src/feature.py"],
            "claimed_changed_files": ["src/feature.py"],
            "blocked_files": [],
            "unmapped_changed_files": [],
            "scope_expansion_required_files": [],
            "out_of_scope_files": [],
        }
        with mock.patch.object(
            gate_scope_guard,
            "evaluate_scope_lock",
            return_value=in_scope,
        ):
            waived_result = gate_evaluate(
                waived,
                trusted_capabilities={
                    waiver_command_id: waiver_run.capability
                },
                live_scope_audit_capability=live_scope_capability,
                route_review_admission_capability=waived_route_capability,
            )
            mismatched = deepcopy(waived)
            mismatched["dirty_patch_waivers"][0][
                "current_fingerprint"
            ] = "7" * 64
            mismatch_result = gate_evaluate(
                mismatched,
                trusted_capabilities={
                    waiver_command_id: waiver_run.capability
                },
                live_scope_audit_capability=live_scope_capability,
                route_review_admission_capability=waived_route_capability,
            )
        if (
            waived_result.get("completion_decision") != "waived_by_user"
            or waived_result.get("waived_dirty_files") != ["src/feature.py"]
            or any(
                "raw_patch" in item
                for item in waived_result.get("dirty_patch_waivers") or []
            )
        ):
            problems.append(
                "valid live dirty patch waiver must downgrade to patch-free "
                "waived_by_user output"
            )
        if (
            mismatch_result.get("completion_decision") != "blocked"
        ):
            problems.append(
                "dirty patch waiver/current fingerprint mismatch must block"
            )
        ignored_waived = deepcopy(waived)
        ignored_waived["command_results"] = []
        ignored_waived["evidence"] = []
        ignored_waived["preexisting_ignored_files"] = ["src/feature.py"]
        ignored_waived["authorized_dirty_files"] = []
        ignored_waived["authorized_dirty_file_reason"] = {}
        ignored_route_capability = issue_route_capability(
            ignored_waived,
            ignored_waived["independent_review_admission"],
        )
        ignored_run = trusted_runner.run_trusted_command(
            verification_context_sha256_value=context_hash(ignored_waived),
            command_id=waiver_command_id,
            command=baseline["command_results"][0]["command"],
            cwd=root,
            evidence_root=root / "ignored-waiver-evidence",
            evidence_id=baseline["evidence"][0]["id"],
            oracle={"type": "output_contains", "all": ["VERIFIED"]},
            timeout_seconds=10,
        )
        ignored_waived["command_results"] = [ignored_run.command_result]
        ignored_waived["evidence"] = [ignored_run.evidence]
        ignored_live_audit = {
            **live_audit,
            "preexisting_ignored_files": ["src/feature.py"],
        }
        ignored_scope_capability = issue_scope_capability(
            ignored_live_audit,
            ignored_waived,
        )
        ignored_result = gate_evaluate(
            ignored_waived,
            trusted_capabilities={
                waiver_command_id: ignored_run.capability
            },
            live_scope_audit_capability=ignored_scope_capability,
            route_review_admission_capability=ignored_route_capability,
        )
        if (
            ignored_result.get("completion_decision") != "waived_by_user"
            or ignored_result.get("waived_dirty_files") != ["src/feature.py"]
        ):
            problems.append(
                "live ignored dirty waiver must survive Verification Gate "
                "without predeclared authorized_dirty_files"
            )

    fresh, fresh_caps = execute_payload(
        root / "fresh-boundary",
        "print('VERIFIED')",
        oracle={"type": "output_contains", "all": ["VERIFIED"]},
    )
    worker_report = deepcopy(fresh)
    worker_report["evidence"][0]["source_type"] = "worker_report"
    if decision(worker_report, fresh_caps) != "blocked":
        problems.append("worker report substitution must be blocked")

    bool_returncode = deepcopy(fresh)
    bool_returncode["command_results"][0]["returncode"] = True
    if decision(bool_returncode, fresh_caps) != "blocked":
        problems.append("boolean returncode substitution must be blocked")

    evidence_path = Path(baseline["evidence"][0]["reference"])
    evidence_path.write_text("tampered output", encoding="utf-8")
    if decision(baseline, capabilities) != "blocked":
        problems.append("evidence modified after execution must be blocked")

    try:
        trusted_runner.run_trusted_command(
            verification_context_sha256_value=trusted_runner.verification_context_sha256(
                fresh
            ),
            command_id="invalid-command",
            command="print fake pass",
            cwd=root,
            evidence_root=root / "invalid",
            evidence_id="invalid-output",
            oracle={"type": "output_contains", "all": ["pass"]},
        )
    except trusted_runner.TrustedRunnerError:
        pass
    else:
        problems.append("trusted runner must reject shell command strings")
    try:
        trusted_runner.run_trusted_command(
            verification_context_sha256_value=trusted_runner.verification_context_sha256(
                fresh
            ),
            command_id="unbounded-timeout",
            command=[sys.executable, "-c", "print('not executed')"],
            cwd=root,
            evidence_root=root / "invalid-timeout",
            evidence_id="unbounded-timeout-output",
            oracle={"type": "output_contains", "all": ["not executed"]},
            timeout_seconds=1e100,
        )
    except trusted_runner.TrustedRunnerError:
        pass
    else:
        problems.append("trusted runner must reject near-unbounded timeout")
    return problems


def check_deployed_copy(source_runtime: Path, root: Path) -> list[str]:
    problems: list[str] = []
    root = root / "deployed-business-project"
    root.mkdir()
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "runtime@example.invalid"],
        cwd=root,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Runtime Test"],
        cwd=root,
        check=True,
    )
    (root / "src").mkdir()
    (root / "src" / "feature.py").write_text("value = 'baseline'\n", encoding="utf-8")
    (root / "src" / "other.py").write_text("value = 'baseline'\n", encoding="utf-8")
    (root / "src" / "same-file.py").write_text(
        "value = 'baseline'\n", encoding="utf-8"
    )
    for name in (
        "expanded.py",
        "forged-expansion.py",
        "missing-receipt.py",
        "waived.py",
        "waiver-companion.py",
    ):
        (root / "src" / name).write_text(
            "value = 'baseline'\n", encoding="utf-8"
        )
    (root / "package-lock.json").write_text("{}\n", encoding="utf-8")
    (root / "snapshots").mkdir()
    (root / "snapshots" / "button.snap").write_text("baseline\n", encoding="utf-8")
    (root / ".gitignore").write_text(
        "codex_context/\ncodex_artifact/\nlegacy.config\n", encoding="utf-8"
    )
    (root / "legacy.config").write_text("preexisting\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-m", "baseline"], cwd=root, check=True)
    initializer = source_runtime.parents[1] / "scripts" / "init_project_runtime.py"
    initialized = subprocess.run(
        [
            sys.executable,
            str(initializer),
            "--implementation-root",
            str(root),
            "--context-root",
            str(root / "codex_context"),
            "--artifact-root",
            str(root / "codex_artifact"),
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if initialized.returncode != 0:
        return [f"real init_project_runtime.py failed: {initialized.stderr}"]
    init_manifest = json.loads(initialized.stdout)
    if init_manifest.get("executable_code_copied") is not False:
        problems.append("initializer must not copy executable runtime code")
    if "runtime_code_root" in init_manifest:
        problems.append("initializer exposed retired project runtime_code_root")
    if (root / "codex_context" / "internal-runtime").exists():
        problems.append("initializer copied executable code into codex_context")
    deployed = source_runtime
    declared_hashes = init_manifest.get("source_hashes", {})
    for name, declared in declared_hashes.items():
        source = source_runtime / name
        if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != declared:
            problems.append(f"repo-private runtime {name} hash mismatch")
    direct_import = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys;"
                f"sys.path.insert(0,{str(deployed)!r});"
                "import verification_gate_runtime;"
                "print(sorted(verification_gate_runtime.FINAL_STATUSES))"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if direct_import.returncode != 0:
        problems.append(
            f"deployed Verification Gate direct import failed: {direct_import.stderr}"
        )
        return problems
    diff_fingerprint_policy = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import json,sys;"
                f"sys.path.insert(0,{str(deployed)!r});"
                "import verification_runtime as runtime;"
                "import verification_gate_core as core;"
                "stable='a'*64;"
                "base={'status':'in_scope','actual_changed_files':['src/a.py'],"
                "'actual_diff':{'task_diff_sha256':stable}};"
                "payload={};"
                "runtime._apply_audit_to_payload(payload,"
                "{'scope_contract':{},'case_sensitive':False,"
                "'preexisting_ignored_files':['src/a.py'],'actual_diff':{}});"
                "waiver_payload={};"
                "runtime._apply_audit_to_payload(waiver_payload,{"
                "'scope_session_id':'1'*32,'scope_contract_sha256':'2'*64,"
                "'baseline_head_sha':'3'*40,'actual_changed_files':['src/a.py'],"
                "'actual_diff':{'task_diff_sha256':stable,"
                "'current_file_states':{'src/a.py':{'fingerprint':'b'*64}}},"
                "'scope_audit_dirty_patch_waivers':[{'file':'src/a.py',"
                "'acceptance_id':'a','authorization_reference':'user-confirmed',"
                "'decision':'accept_current_content_as_authoritative',"
                "'baseline_fingerprint':'c'*64,'current_fingerprint':'b'*64,"
                "'task_diff_sha256':stable,"
                "'authorized_at':'2026-07-27T00:00:00Z'}]});"
                "print(json.dumps(["
                "runtime._verification_command_modified_scope(base,base),"
                "runtime._verification_command_modified_scope("
                "{'status':'in_scope','actual_changed_files':['src/a.py']},base),"
                "runtime._verification_command_modified_scope("
                "{'status':'in_scope','actual_changed_files':[]},"
                "{'status':'in_scope','actual_changed_files':[]}),"
                "payload.get('case_sensitive'),"
                "payload.get('preexisting_ignored_files'),"
                "waiver_payload['dirty_patch_waivers'][0]['file'],"
                "waiver_payload['current_file_fingerprints']['src/a.py'],"
                "waiver_payload['dirty_patch_waiver_receipt_errors'],"
                "runtime._verification_context_sha256(waiver_payload)=="
                "core._verification_context_sha256(waiver_payload),"
                "'raw_patch' in waiver_payload['dirty_patch_waivers'][0]"
                "]))"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    try:
        diff_fingerprint_policy_result = json.loads(
            diff_fingerprint_policy.stdout
        )
    except json.JSONDecodeError:
        diff_fingerprint_policy_result = None
    if (
        diff_fingerprint_policy.returncode != 0
        or diff_fingerprint_policy_result
        != [
            False,
            True,
            False,
            False,
            ["src/a.py"],
            "src/a.py",
            "b" * 64,
            [],
            True,
            False,
        ]
    ):
        problems.append(
            "deployed task diff fingerprint fail-closed/read-only policy failed: "
            + diff_fingerprint_policy.stdout
            + diff_fingerprint_policy.stderr
        )
    context_binding_script = (
        "from copy import deepcopy\n"
        "import json,sys\n"
        f"sys.path.insert(0,{str(deployed)!r})\n"
        "import verification_gate_core as gate\n"
        "base={\n"
        "'primary_goal':'goal',\n"
        "'acceptance_criteria':[{'id':'a','criterion':'criterion',"
        "'command_ids':['c'],'evidence_ids':['e']}],\n"
        "'repository_root':'/repo','scope_session_id':'1'*32,\n"
        "'scope_contract_sha256':'2'*64,'baseline_head_sha':'3'*40,\n"
        "'baseline_dirty_snapshot_hash':'4'*64,\n"
        "'actual_diff_source':'git_scope_session','task_diff_sha256':'5'*64,\n"
        "'actual_changed_files':['src/a.py'],'claimed_changed_files':['src/a.py'],\n"
        "'allowed_paths':['src/a.py'],'expected_write_paths':['src/a.py'],\n"
        "'expected_write_roots':[],'no_touch':['vendor/'],\n"
        "'preexisting_dirty_files':['notes.txt'],\n"
        "'authorized_dirty_files':['notes.txt'],\n"
        "'authorized_dirty_file_reason':{'notes.txt':'user'},\n"
        "'authorized_scope_expansions':['src/a.py'],\n"
        "'scope_expansion_authorizations':[{'file':'src/a.py',"
        "'acceptance_id':'a','authorization_reference':'user-1'}],\n"
        "'change_scope_map':[{'file':'src/a.py','acceptance_id':'a'}],\n"
        "'change_budget':{'expected_files':['src/a.py']},\n"
        "'path_authorizations':['src/a.py'],\n"
        "'path_authorization_records':[{'file':'src/a.py',"
        "'acceptance_id':'a','prewrite_fingerprint':'clean'}],\n"
        "'dirty_patch_preservation':{'notes.txt':{'preserved':True}},\n"
        "'dirty_patch_waivers':[{'file':'notes.txt','acceptance_id':'a',"
        "'authorization_reference':'user-confirmed','decision':"
        "'accept_current_content_as_authoritative','baseline_fingerprint':'6'*64,"
        "'current_fingerprint':'7'*64,'task_diff_sha256':'5'*64,"
        "'authorized_at':'2026-07-27T00:00:00Z'}],\n"
        "'current_file_fingerprints':{'src/a.py':'8'*64,'notes.txt':'7'*64},\n"
        "'renamed_files':[{'old':'src/old.py','new':'src/a.py'}],\n"
        "'case_sensitive':True,\n"
        "}\n"
        "mutations={key:('changed' if isinstance(value,str) else "
        "False if isinstance(value,bool) else ['changed'] if isinstance(value,list) "
        "else {'changed':True}) for key,value in base.items()}\n"
        "baseline=gate._verification_context_sha256(base)\n"
        "missing=[]\n"
        "for key,value in mutations.items():\n"
        "    candidate=deepcopy(base); candidate[key]=value\n"
        "    if gate._verification_context_sha256(candidate)==baseline:\n"
        "        missing.append(key)\n"
        "print(json.dumps(missing))\n"
    )
    context_binding = subprocess.run(
        [sys.executable, "-c", context_binding_script],
        check=False,
        capture_output=True,
        text=True,
    )
    try:
        unbound_context_fields = json.loads(context_binding.stdout)
    except json.JSONDecodeError:
        unbound_context_fields = None
    if context_binding.returncode != 0 or unbound_context_fields != []:
        problems.append(
            "deployed verification context omitted Scope Lock fields: "
            + context_binding.stdout
            + context_binding.stderr
        )
    bounded_timeout_script = (
        "import pathlib,sys\n"
        f"sys.path.insert(0,{str(deployed)!r})\n"
        "import bounded_subprocess\n"
        "for value in (float('nan'),float('inf'),float('-inf')):\n"
        "    try:\n"
        "        bounded_subprocess.run_bounded("
        "[sys.executable,'-c','pass'],cwd=pathlib.Path.cwd(),env={},"
        "timeout_seconds=value,max_output_bytes=8)\n"
        "    except bounded_subprocess.BoundedSubprocessError:\n"
        "        pass\n"
        "    else:\n"
        "        raise AssertionError(value)\n"
    )
    bounded_timeout_check = subprocess.run(
        [
            sys.executable,
            "-c",
            bounded_timeout_script,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if bounded_timeout_check.returncode != 0:
        problems.append("bounded runner must reject non-finite timeouts directly")
    contract = {
        "acceptance_criteria": [
            {
                "id": "deployed",
                "criterion": "copied runtime executes verification",
                "status": "pass",
                "command_ids": ["deployed-command"],
                "evidence_ids": ["deployed-output"],
            }
        ],
        "commands": [
            {
                "id": "deployed-command",
                "argv": [
                    sys.executable,
                    str(root / "verification_fixture.py"),
                    "DEPLOYED_PASS",
                ],
                "evidence_id": "deployed-output",
                "oracle": {
                    "type": "output_contains",
                    "all": ["DEPLOYED_PASS"],
                    "none": ["failed", "error", "traceback"],
                    "ignore_case": True,
                },
            }
        ],
        "claimed_changed_files": [],
        "allowed_paths": [],
    }
    (root / "verification_fixture.py").write_text(
        (
            "import subprocess,sys,time\n"
            "mode = sys.argv[1]\n"
            "if mode == 'TIMEOUT':\n"
            "    subprocess.Popen([sys.executable, '-c', sys.argv[2]])\n"
            "    print('TREE_STARTED', flush=True)\n"
            "    time.sleep(30)\n"
            "elif mode == 'DANGEROUS_OUTPUT':\n"
            "    print('1 passed\\\\n1 failed')\n"
            "elif mode == 'MUTATE':\n"
            "    import pathlib\n"
            "    pathlib.Path(sys.argv[2]).write_text('mutated\\n', encoding='utf-8')\n"
            "    print('MUTATED')\n"
            "else:\n"
            "    print(mode)\n"
        ),
        encoding="utf-8",
    )
    contract_path = root / "deployed-contract.json"
    contract_path.write_text(json.dumps(contract), encoding="utf-8")
    completed = run_with_host_admission(
        deployed,
        contract_path,
        root,
        root,
    )
    if completed.returncode != 0:
        problems.append(
            f"copied runtime run-and-evaluate failed: {completed.stderr}"
        )
    else:
        result = json.loads(completed.stdout)
        if result.get("completion_decision") != "pass":
            problems.append("copied runtime did not produce pass")

    session_root = root.parent / "deployed-scope-sessions"
    contract_root = root.parent / "deployed-contracts"
    contract_root.mkdir()
    scope_environment = dict(os.environ)
    scope_environment["WUYONG_SCOPE_SESSION_ROOT"] = str(session_root)

    def create_scope_session(
        expected: list[str],
        *,
        authorized_dirty_files: list[str] | None = None,
    ) -> dict:
        authorized_dirty_files = list(authorized_dirty_files or [])
        scope_contract = {
            "primary_goal": "deployed Scope Guard audit",
            "acceptance": [{"id": "deployed"}],
            "expected_write_paths": expected,
            "no_touch": ["vendor/"],
            "authorized_dirty_files": authorized_dirty_files,
            "authorized_dirty_file_reason": {
                file: "user accepted current content"
                for file in authorized_dirty_files
            },
            "change_budget": {
                "expected_files": expected,
                "expected_module_roots": ["src"] if expected else [],
                "expected_module_count": 1 if expected else 0,
                "material_expansion_signals": [],
            },
        }
        created = subprocess.run(
            [
                sys.executable,
                str(deployed / "scope_guard.py"),
                "create-session",
                "--repository-root",
                str(root),
                "--session-root",
                str(session_root),
                "--input-json",
                json.dumps(scope_contract),
            ],
            check=False,
            capture_output=True,
            text=True,
            env=scope_environment,
        )
        if created.returncode != 0:
            raise RuntimeError(created.stdout or created.stderr)
        return json.loads(created.stdout)

    def close_active_scope_session(session: dict, scenario: str) -> None:
        session_id = session["scope_session_id"]
        if not (session_root / f"{session_id}.json").exists():
            return
        closed = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import pathlib,sys;"
                    f"sys.path.insert(0,{str(deployed)!r});"
                    "import git_scope;"
                    f"root=pathlib.Path({str(session_root)!r});"
                    f"session=git_scope.load_scope_session({session_id!r},root);"
                    "git_scope.close_scope_session(session,root)"
                ),
            ],
            check=False,
            capture_output=True,
            text=True,
            env=scope_environment,
        )
        if closed.returncode != 0:
            problems.append(
                f"could not close deployed Scope Session after {scenario}: "
                + closed.stdout
                + closed.stderr
            )

    (root / "src" / "waived.py").write_text(
        "value = 'preexisting-user-change'\n",
        encoding="utf-8",
    )
    waiver_session = create_scope_session(
        ["src/waived.py", "src/waiver-companion.py"],
        authorized_dirty_files=["src/waived.py"],
    )
    (root / "src" / "waived.py").write_text(
        "value = 'accepted-authoritative-content'\n",
        encoding="utf-8",
    )
    waiver_reference = "user-confirmed-authoritative-content"
    waiver_authorization = subprocess.run(
        [
            sys.executable,
            str(deployed / "scope_guard.py"),
            "authorize-dirty-waiver",
            "--scope-session-id",
            waiver_session["scope_session_id"],
            "--session-root",
            str(session_root),
            "--input-json",
            json.dumps(
                {
                    "file": "src/waived.py",
                    "acceptance_id": "deployed",
                    "authorization_reference": waiver_reference,
                    "decision": "accept_current_content_as_authoritative",
                }
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        env=scope_environment,
    )
    if waiver_authorization.returncode != 0:
        problems.append(
            "deployed Scope Guard rejected valid dirty patch waiver: "
            + waiver_authorization.stdout
            + waiver_authorization.stderr
        )
    else:
        (root / "src" / "waiver-companion.py").write_text(
            "value = 'changed-after-waiver-authorization'\n",
            encoding="utf-8",
        )
        waiver_contract = json.loads(json.dumps(contract))
        waiver_contract.update(
            {
                "scope_session_id": waiver_session["scope_session_id"],
                "scope_contract_sha256": waiver_session[
                    "scope_contract_sha256"
                ],
                "claimed_changed_files": [
                    "src/waived.py",
                    "src/waiver-companion.py",
                ],
                "change_scope_map": [
                    {
                        "file": "src/waived.py",
                        "acceptance_id": "deployed",
                        "reason": "requested_change",
                        "authorization_source": "explicit_user_scope",
                    },
                    {
                        "file": "src/waiver-companion.py",
                        "acceptance_id": "deployed",
                        "reason": "requested_change",
                        "authorization_source": "initial_scope_lock",
                    },
                ],
            }
        )
        waiver_path = contract_root / "authorized-dirty-waiver-contract.json"
        waiver_path.write_text(json.dumps(waiver_contract), encoding="utf-8")
        waiver_run = run_with_host_admission(
            deployed,
            waiver_path,
            root,
            root,
            env=scope_environment,
        )
        waiver_result = json.loads(waiver_run.stdout)
        cleaned_waivers = waiver_result.get("dirty_patch_waivers") or []
        if (
            waiver_run.returncode == 0
            or waiver_result.get("completion_decision") != "waived_by_user"
            or waiver_result.get("waived_dirty_files") != ["src/waived.py"]
            or len(cleaned_waivers) != 1
            or cleaned_waivers[0].get("authorization_reference")
            != waiver_reference
            or set(cleaned_waivers[0])
            != {
                "file",
                "acceptance_id",
                "authorization_reference",
                "decision",
                "baseline_fingerprint",
                "current_fingerprint",
                "task_diff_sha256",
                "authorized_at",
            }
        ):
            problems.append(
                "Verification must expose a cleaned dirty waiver and downgrade "
                "the completion decision: "
                + waiver_run.stdout
            )
    close_active_scope_session(waiver_session, "valid dirty patch waiver")

    stale_session = create_scope_session(
        ["src/waived.py"],
        authorized_dirty_files=["src/waived.py"],
    )
    (root / "src" / "waived.py").write_text(
        "value = 'second-authoritative-content'\n",
        encoding="utf-8",
    )
    stale_authorization = subprocess.run(
        [
            sys.executable,
            str(deployed / "scope_guard.py"),
            "authorize-dirty-waiver",
            "--scope-session-id",
            stale_session["scope_session_id"],
            "--session-root",
            str(session_root),
            "--input-json",
            json.dumps(
                {
                    "file": "src/waived.py",
                    "acceptance_id": "deployed",
                    "authorization_reference": "user-confirmed-second-content",
                    "decision": "accept_current_content_as_authoritative",
                }
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        env=scope_environment,
    )
    if stale_authorization.returncode == 0:
        (root / "src" / "waived.py").write_text(
            "value = 'changed-after-waiver'\n",
            encoding="utf-8",
        )
        stale_contract = json.loads(json.dumps(contract))
        stale_contract.update(
            {
                "scope_session_id": stale_session["scope_session_id"],
                "scope_contract_sha256": stale_session[
                    "scope_contract_sha256"
                ],
                "claimed_changed_files": ["src/waived.py"],
                "change_scope_map": [
                    {
                        "file": "src/waived.py",
                        "acceptance_id": "deployed",
                        "reason": "requested_change",
                        "authorization_source": "explicit_user_scope",
                    }
                ],
            }
        )
        stale_path = contract_root / "stale-dirty-waiver-contract.json"
        stale_path.write_text(json.dumps(stale_contract), encoding="utf-8")
        stale_run = subprocess.run(
            [
                sys.executable,
                str(deployed / "foundationctl.py"),
                "verification",
                "run-and-evaluate",
                "--contract",
                str(stale_path),
                "--repository-root",
                str(root),
                "--cwd",
                str(root),
                "--format",
                "json",
            ],
            check=False,
            capture_output=True,
            text=True,
            env=scope_environment,
        )
        stale_result = json.loads(stale_run.stdout)
        if (
            stale_run.returncode == 0
            or stale_result.get("completion_decision") != "blocked"
        ):
            problems.append(
                "waived file fingerprint change must invalidate its receipt: "
                + stale_run.stdout
            )
    else:
        problems.append(
            "could not construct stale dirty waiver regression: "
            + stale_authorization.stdout
            + stale_authorization.stderr
        )
    close_active_scope_session(stale_session, "stale dirty patch waiver")

    def authorize_scope_expansion(
        session: dict,
        file: str,
        authorization_reference: str,
    ) -> bool:
        expansion = subprocess.run(
            [
                sys.executable,
                str(deployed / "scope_guard.py"),
                "authorize-expansion",
                "--scope-session-id",
                session["scope_session_id"],
                "--session-root",
                str(session_root),
                "--input-json",
                json.dumps(
                    {
                        "file": file,
                        "acceptance_id": "deployed",
                        "authorization_reference": authorization_reference,
                    }
                ),
            ],
            check=False,
            capture_output=True,
            text=True,
            env=scope_environment,
        )
        if expansion.returncode != 0:
            problems.append(
                "deployed Scope Guard rejected a valid expansion receipt: "
                + expansion.stdout
                + expansion.stderr
            )
            return False
        path_authorization = subprocess.run(
            [
                sys.executable,
                str(deployed / "scope_guard.py"),
                "authorize-path",
                "--scope-session-id",
                session["scope_session_id"],
                "--session-root",
                str(session_root),
                "--input-json",
                json.dumps(
                    {
                        "file": file,
                        "acceptance_id": "deployed",
                        "reason": "requested_change",
                        "authorization_source": "authorized_scope_expansion",
                        "causal_evidence": {
                            "type": "authorized_scope_expansion",
                            "reference": authorization_reference,
                        },
                    }
                ),
            ],
            check=False,
            capture_output=True,
            text=True,
            env=scope_environment,
        )
        if path_authorization.returncode != 0:
            problems.append(
                "deployed Scope Guard rejected a path backed by an expansion "
                "receipt: "
                + path_authorization.stdout
                + path_authorization.stderr
            )
            return False
        return True

    legacy_session = create_scope_session([])
    legacy_session_mutation = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import pathlib,sys;"
                f"sys.path.insert(0,{str(deployed)!r});"
                "import scope_guard as guard;"
                f"session_root=pathlib.Path({str(session_root)!r});"
                f"session_id={legacy_session['scope_session_id']!r};"
                "session=guard.git_scope.load_scope_session("
                "session_id,session_root);"
                "baseline=session['scope_baseline'];"
                "baseline.pop('ignored_files',None);"
                "baseline.pop('audit_coverage',None);"
                "baseline['preexisting_dirty_files']=[path for path in "
                "baseline['preexisting_dirty_files'] if path!='legacy.config'];"
                "baseline['file_states'].pop('legacy.config',None);"
                "guard.git_scope.update_scope_session(session,session_root)"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        env=scope_environment,
    )
    if legacy_session_mutation.returncode != 0:
        problems.append(
            "could not construct a legacy ignored-file baseline: "
            + legacy_session_mutation.stderr
        )
    else:
        legacy_contract = json.loads(json.dumps(contract))
        legacy_contract.update(
            {
                "scope_session_id": legacy_session["scope_session_id"],
                "scope_contract_sha256": legacy_session[
                    "scope_contract_sha256"
                ],
            }
        )
        legacy_path = contract_root / "legacy-ignored-baseline.json"
        legacy_path.write_text(json.dumps(legacy_contract), encoding="utf-8")
        legacy_run = subprocess.run(
            [
                sys.executable,
                str(deployed / "foundationctl.py"),
                "verification",
                "run-and-evaluate",
                "--contract",
                str(legacy_path),
                "--repository-root",
                str(root),
                "--cwd",
                str(root),
                "--format",
                "json",
            ],
            check=False,
            capture_output=True,
            text=True,
            env=scope_environment,
        )
        legacy_result = json.loads(legacy_run.stdout)
        legacy_coverage = (
            (legacy_result.get("scope_audit") or {})
            .get("actual_diff", {})
            .get("audit_coverage", {})
        )
        if (
            legacy_run.returncode == 0
            or legacy_result.get("completion_decision") == "pass"
            or legacy_coverage.get("ignored_nonvolatile")
            != "legacy_baseline_unavailable"
        ):
            problems.append(
                "Verification converted incomplete legacy ignored-file coverage "
                "into pass: "
                + legacy_run.stdout
            )
    close_active_scope_session(legacy_session, "legacy ignored-file baseline")

    scoped_session = create_scope_session(["src/feature.py"])
    (root / "src" / "feature.py").write_text("value = 'fixed'\n", encoding="utf-8")
    scoped_contract = json.loads(json.dumps(contract))
    scoped_contract.update(
        {
            "scope_session_id": scoped_session["scope_session_id"],
            "scope_contract_sha256": scoped_session["scope_contract_sha256"],
            "claimed_changed_files": ["src/feature.py"],
            "change_scope_map": [
                {
                    "file": "src/feature.py",
                    "acceptance_id": "deployed",
                    "reason": "requested_change",
                    "authorization_source": "initial_scope_lock",
                }
            ],
        }
    )
    scoped_path = contract_root / "deployed-scoped-contract.json"
    scoped_path.write_text(json.dumps(scoped_contract), encoding="utf-8")
    scoped_run = run_with_host_admission(
        deployed,
        scoped_path,
        root,
        root,
        env=scope_environment,
    )
    if (
        scoped_run.returncode != 0
        or json.loads(scoped_run.stdout).get("completion_decision") != "pass"
    ):
        problems.append("initialized runtime did not enforce and pass real scoped Git diff: " + scoped_run.stdout)
    close_active_scope_session(scoped_session, "real scoped Git diff")

    expansion_session = create_scope_session([])
    expansion_reference = "user-expansion-deployed"
    if authorize_scope_expansion(
        expansion_session,
        "src/expanded.py",
        expansion_reference,
    ):
        (root / "src" / "expanded.py").write_text(
            "value = 'expanded'\n", encoding="utf-8"
        )
        expansion_contract = json.loads(json.dumps(contract))
        expansion_contract.update(
            {
                "scope_session_id": expansion_session["scope_session_id"],
                "scope_contract_sha256": expansion_session[
                    "scope_contract_sha256"
                ],
                "claimed_changed_files": ["src/expanded.py"],
                "change_scope_map": [
                    {
                        "file": "src/expanded.py",
                        "acceptance_id": "deployed",
                        "reason": "requested_change",
                        "authorization_source": "authorized_scope_expansion",
                        "causal_evidence": {
                            "type": "authorized_scope_expansion",
                            "reference": expansion_reference,
                        },
                    }
                ],
            }
        )
        expansion_path = contract_root / "authorized-expansion-contract.json"
        expansion_path.write_text(
            json.dumps(expansion_contract), encoding="utf-8"
        )
        expansion_run = run_with_host_admission(
            deployed,
            expansion_path,
            root,
            root,
            env=scope_environment,
        )
        expansion_result = json.loads(expansion_run.stdout)
        if (
            expansion_run.returncode != 0
            or expansion_result.get("completion_decision") != "pass"
            or expansion_result.get("task_diff_sha256") is None
        ):
            problems.append(
                "Verification Gate rejected a valid session expansion receipt: "
                + expansion_run.stdout
            )
    close_active_scope_session(expansion_session, "valid scope expansion")

    forged_session = create_scope_session([])
    forged_reference = "user-expansion-forged-check"
    if authorize_scope_expansion(
        forged_session,
        "src/forged-expansion.py",
        forged_reference,
    ):
        (root / "src" / "forged-expansion.py").write_text(
            "value = 'forged'\n", encoding="utf-8"
        )
        forged_contract = json.loads(json.dumps(contract))
        forged_contract.update(
            {
                "scope_session_id": forged_session["scope_session_id"],
                "scope_contract_sha256": forged_session[
                    "scope_contract_sha256"
                ],
                "claimed_changed_files": ["src/forged-expansion.py"],
                "change_scope_map": [
                    {
                        "file": "src/forged-expansion.py",
                        "acceptance_id": "deployed",
                        "reason": "requested_change",
                        "authorization_source": "authorized_scope_expansion",
                        "causal_evidence": {
                            "type": "authorized_scope_expansion",
                            "reference": "forged-user-reference",
                        },
                    }
                ],
            }
        )
        forged_path = contract_root / "forged-expansion-contract.json"
        forged_path.write_text(json.dumps(forged_contract), encoding="utf-8")
        forged_run = subprocess.run(
            [
                sys.executable,
                str(deployed / "foundationctl.py"),
                "verification",
                "run-and-evaluate",
                "--contract",
                str(forged_path),
                "--repository-root",
                str(root),
                "--cwd",
                str(root),
                "--format",
                "json",
            ],
            check=False,
            capture_output=True,
            text=True,
            env=scope_environment,
        )
        forged_result = json.loads(forged_run.stdout)
        if (
            forged_run.returncode == 0
            or forged_result.get("completion_decision") != "blocked"
        ):
            problems.append(
                "Verification Gate accepted a forged expansion receipt: "
                + forged_run.stdout
            )
    close_active_scope_session(forged_session, "forged scope expansion")

    missing_receipt_session = create_scope_session([])
    (root / "src" / "missing-receipt.py").write_text(
        "value = 'missing'\n", encoding="utf-8"
    )
    missing_receipt_contract = json.loads(json.dumps(contract))
    missing_receipt_contract.update(
        {
            "scope_session_id": missing_receipt_session["scope_session_id"],
            "scope_contract_sha256": missing_receipt_session[
                "scope_contract_sha256"
            ],
            "claimed_changed_files": ["src/missing-receipt.py"],
            "change_scope_map": [
                {
                    "file": "src/missing-receipt.py",
                    "acceptance_id": "deployed",
                    "reason": "requested_change",
                    "authorization_source": "authorized_scope_expansion",
                    "causal_evidence": {
                        "type": "authorized_scope_expansion",
                        "reference": "receipt-does-not-exist",
                    },
                }
            ],
        }
    )
    missing_receipt_path = contract_root / "missing-expansion-receipt.json"
    missing_receipt_path.write_text(
        json.dumps(missing_receipt_contract), encoding="utf-8"
    )
    missing_receipt_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(missing_receipt_path),
            "--repository-root",
            str(root),
            "--cwd",
            str(root),
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
        env=scope_environment,
    )
    missing_receipt_result = json.loads(missing_receipt_run.stdout)
    if (
        missing_receipt_run.returncode == 0
        or missing_receipt_result.get("completion_decision") != "blocked"
    ):
        problems.append(
            "Verification Gate accepted an expansion without a session receipt: "
            + missing_receipt_run.stdout
        )
    close_active_scope_session(
        missing_receipt_session,
        "missing scope expansion receipt",
    )

    preloaded_contract = json.loads(json.dumps(contract))
    preloaded_contract["authorized_scope_expansions"] = ["src/expanded.py"]
    preloaded_path = contract_root / "preloaded-expansion-contract.json"
    preloaded_path.write_text(json.dumps(preloaded_contract), encoding="utf-8")
    preloaded_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(preloaded_path),
            "--repository-root",
            str(root),
            "--cwd",
            str(root),
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    preloaded_result = json.loads(preloaded_run.stdout)
    if (
        preloaded_run.returncode == 0
        or preloaded_result.get("completion_decision") != "blocked"
    ):
        problems.append(
            "Verification contract accepted preloaded scope expansion paths: "
            + preloaded_run.stdout
        )

    same_file_session = create_scope_session(["src/same-file.py"])
    (root / "src" / "same-file.py").write_text(
        "value = 'fixed'\n", encoding="utf-8"
    )
    same_file_contract = json.loads(json.dumps(contract))
    same_file_contract.update(
        {
            "scope_session_id": same_file_session["scope_session_id"],
            "scope_contract_sha256": same_file_session["scope_contract_sha256"],
            "claimed_changed_files": ["src/same-file.py"],
            "change_scope_map": [
                {
                    "file": "src/same-file.py",
                    "acceptance_id": "deployed",
                    "reason": "requested_change",
                    "authorization_source": "initial_scope_lock",
                }
            ],
        }
    )
    same_file_contract["commands"][0]["argv"] = [
        sys.executable,
        str(root / "verification_fixture.py"),
        "MUTATE",
        str(root / "src" / "same-file.py"),
    ]
    same_file_contract["commands"][0]["oracle"] = {
        "type": "output_contains",
        "all": ["MUTATED"],
    }
    same_file_path = contract_root / "same-file-mutation-contract.json"
    same_file_path.write_text(json.dumps(same_file_contract), encoding="utf-8")
    same_file_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(same_file_path),
            "--repository-root",
            str(root),
            "--cwd",
            str(root),
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
        env=scope_environment,
    )
    same_file_result = json.loads(same_file_run.stdout)
    if (
        same_file_run.returncode == 0
        or same_file_result.get("reason")
        != "verification_command_modified_scope"
        or not same_file_result.get("pre_verification_task_diff_sha256")
        or not same_file_result.get("post_verification_task_diff_sha256")
        or same_file_result["pre_verification_task_diff_sha256"]
        == same_file_result["post_verification_task_diff_sha256"]
    ):
        problems.append(
            "verification mutation of an already changed file escaped task diff "
            "fingerprint enforcement: "
            + same_file_run.stdout
        )
    close_active_scope_session(same_file_session, "same-file verification mutation")

    mismatch_session = create_scope_session(["src/other.py"])
    (root / "src" / "other.py").write_text("value = 'fixed'\n", encoding="utf-8")
    (root / "src" / "hidden.py").write_text("hidden = True\n", encoding="utf-8")
    mismatch_contract = json.loads(json.dumps(contract))
    mismatch_contract.update(
        {
            "scope_session_id": mismatch_session["scope_session_id"],
            "scope_contract_sha256": mismatch_session["scope_contract_sha256"],
            "claimed_changed_files": ["src/other.py"],
            "change_scope_map": [
                {
                    "file": "src/other.py",
                    "acceptance_id": "deployed",
                    "reason": "requested_change",
                    "authorization_source": "initial_scope_lock",
                }
            ],
        }
    )
    mismatch_path = contract_root / "deployed-mismatch-contract.json"
    mismatch_path.write_text(json.dumps(mismatch_contract), encoding="utf-8")
    mismatch_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(mismatch_path),
            "--repository-root",
            str(root),
            "--cwd",
            str(root),
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
        env=scope_environment,
    )
    mismatch_result = json.loads(mismatch_run.stdout)
    if (
        mismatch_run.returncode == 0
        or mismatch_result.get("reason") != "changed_file_claim_mismatch"
    ):
        problems.append("initialized runtime accepted an omitted actual Git Changed File")
    close_active_scope_session(mismatch_session, "omitted actual changed file")

    for target in ("package-lock.json", "snapshots/button.snap"):
        mutation_session = create_scope_session([])
        mutation_contract = json.loads(json.dumps(contract))
        mutation_contract["scope_session_id"] = mutation_session["scope_session_id"]
        mutation_contract["scope_contract_sha256"] = mutation_session[
            "scope_contract_sha256"
        ]
        mutation_contract["commands"][0]["argv"] = [
            sys.executable,
            str(root / "verification_fixture.py"),
            "MUTATE",
            str(root / target),
        ]
        mutation_contract["commands"][0]["oracle"] = {
            "type": "output_contains",
            "all": ["MUTATED"],
        }
        mutation_path = contract_root / f"mutation-{target.replace('/', '-')}.json"
        mutation_path.write_text(json.dumps(mutation_contract), encoding="utf-8")
        mutation_run = subprocess.run(
            [
                sys.executable,
                str(deployed / "foundationctl.py"),
                "verification",
                "run-and-evaluate",
                "--contract",
                str(mutation_path),
                "--repository-root",
                str(root),
                "--cwd",
                str(root),
                "--format",
                "json",
            ],
            check=False,
            capture_output=True,
            text=True,
            env=scope_environment,
        )
        mutation_result = json.loads(mutation_run.stdout)
        if (
            mutation_run.returncode == 0
            or mutation_result.get("reason")
            != "verification_command_modified_scope"
        ):
            problems.append(f"verification mutation escaped Scope Guard: {target}: " + mutation_run.stdout)
        close_active_scope_session(
            mutation_session,
            f"verification mutation of {target}",
        )

    artifact_root = root / "codex_artifact"
    evidence_root = artifact_root / "verification"
    first = run_with_host_admission(
        deployed,
        contract_path,
        root,
        root,
        artifact_root=artifact_root,
        evidence_root=evidence_root,
    )
    second = run_with_host_admission(
        deployed,
        contract_path,
        root,
        root,
        artifact_root=artifact_root,
        evidence_root=evidence_root,
    )
    if first.returncode or second.returncode:
        problems.append("repeated persistent verification failed: " + first.stdout + second.stdout)
    else:
        first_result = json.loads(first.stdout)
        second_result = json.loads(second.stdout)
        first_path = Path(first_result["accepted_evidence"][0]["reference"])
        second_path = Path(second_result["accepted_evidence"][0]["reference"])
        first_sha = first_result["accepted_evidence"][0]["sha256"]
        actual_first_sha = hashlib.sha256(first_path.read_bytes()).hexdigest()
        if (
            first_path == second_path
            or not first_path.is_file()
            or not second_path.is_file()
            or actual_first_sha != first_sha
        ):
            problems.append(
                "repeated command ids must retain distinct valid evidence files"
            )
        if os.name != "nt" and stat.S_IMODE(first_path.stat().st_mode) != 0o600:
            problems.append("persistent evidence must be created with mode 0600")

    external_artifact_root = root.parent / "external-artifact-root"
    external_evidence_root = external_artifact_root / "verification"
    external_persistent = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "--artifact-root",
            str(external_artifact_root),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(contract_path),
            "--repository-root",
            str(root),
            "--cwd",
            str(root),
            "--evidence-root",
            str(external_evidence_root),
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if (
        external_persistent.returncode == 0
        or json.loads(external_persistent.stdout).get("completion_decision")
        != "blocked"
    ):
        problems.append("persistent evidence outside repository must be blocked")
        if os.name == "nt":
            dacl_check = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import pathlib,sys;"
                        f"sys.path.insert(0,{str(deployed)!r});"
                        "import secure_evidence_file;"
                        f"print(secure_evidence_file.windows_dacl_sddl(pathlib.Path({str(first_path)!r})))"
                    ),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            sddl = dacl_check.stdout.strip()
            broad_sids = (";;;WD)", ";;;AU)", ";;;BU)", ";;;AN)")
            if (
                dacl_check.returncode != 0
                or not sddl.startswith("D:P")
                or ";;;OW)" not in sddl
                or any(item in sddl for item in broad_sids)
            ):
                problems.append(
                    f"Windows evidence DACL is not protected owner-only: {sddl}"
                )

    def initialize_process_tree_repository(name: str) -> Path:
        project_root = root.parent / name
        project_root.mkdir()
        subprocess.run(
            ["git", "init"],
            cwd=project_root,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.email", "runtime@example.invalid"],
            cwd=project_root,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Runtime Test"],
            cwd=project_root,
            check=True,
        )
        (project_root / ".gitignore").write_text(
            "codex_artifact/\n", encoding="utf-8"
        )
        return project_root

    def commit_process_tree_baseline(project_root: Path) -> None:
        subprocess.run(["git", "add", "."], cwd=project_root, check=True)
        subprocess.run(
            ["git", "commit", "-m", "baseline"],
            cwd=project_root,
            check=True,
            capture_output=True,
        )

    timeout_tree_root = initialize_process_tree_repository(
        "timeout-tree-project"
    )
    (timeout_tree_root / "verification_fixture.py").write_bytes(
        (root / "verification_fixture.py").read_bytes()
    )
    escape_marker = timeout_tree_root / "timeout-grandchild-escaped.txt"
    grandchild_code = (
        "import pathlib,time;"
        "time.sleep(1.2);"
        f"pathlib.Path({str(escape_marker)!r}).write_text('escaped',encoding='utf-8')"
    )
    timeout_contract = json.loads(json.dumps(contract))
    timeout_contract["commands"][0]["argv"] = [
        sys.executable,
        str(timeout_tree_root / "verification_fixture.py"),
        "TIMEOUT",
        grandchild_code,
    ]
    timeout_contract["commands"][0]["timeout_seconds"] = 0.3
    timeout_contract["commands"][0]["oracle"] = {
        "type": "output_contains",
        "all": ["TREE_STARTED"],
    }
    timeout_path = timeout_tree_root / "timeout-tree-contract.json"
    timeout_path.write_text(json.dumps(timeout_contract), encoding="utf-8")
    commit_process_tree_baseline(timeout_tree_root)
    timeout_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(timeout_path),
            "--repository-root",
            str(timeout_tree_root),
            "--cwd",
            str(timeout_tree_root),
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    time.sleep(1.5)
    if timeout_run.returncode == 0:
        problems.append("timed-out process tree must not pass verification")
    if escape_marker.exists():
        problems.append("timed-out grandchild process escaped tree cleanup")

    # Keep the shared-deadline integration fixture independent from the many
    # dirty/ignored artifacts accumulated by the preceding deployed-runtime
    # scenarios.  The real Verification path still performs its before/after
    # Git audits, but against a minimal repository so this assertion measures
    # process-tree containment instead of unrelated fixture growth.
    leader_exit_root = initialize_process_tree_repository(
        "leader-exit-project"
    )
    leader_exit_marker = leader_exit_root / "leader-exit-grandchild-escaped.txt"
    leader_exit_grandchild = (
        "import pathlib,time;"
        "time.sleep(1.2);"
        f"pathlib.Path({str(leader_exit_marker)!r}).write_text('escaped',encoding='utf-8')"
    )
    leader_exit_parent = (
        "import subprocess,sys;"
        f"subprocess.Popen([sys.executable,'-c',{leader_exit_grandchild!r}]);"
        "print('LEADER_EXITED',flush=True)"
    )
    leader_exit_contract = json.loads(json.dumps(contract))
    leader_exit_contract["commands"][0]["argv"] = [
        sys.executable,
        "-c",
        leader_exit_parent,
    ]
    leader_exit_contract["commands"][0]["timeout_seconds"] = 0.3
    leader_exit_contract["commands"][0]["oracle"] = {
        "type": "output_contains",
        "all": ["LEADER_EXITED"],
    }
    leader_exit_path = leader_exit_root / "leader-exit-tree-contract.json"
    leader_exit_path.write_text(
        json.dumps(leader_exit_contract), encoding="utf-8"
    )
    commit_process_tree_baseline(leader_exit_root)
    leader_exit_started = time.monotonic()
    leader_exit_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(leader_exit_path),
            "--repository-root",
            str(leader_exit_root),
            "--cwd",
            str(leader_exit_root),
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    leader_exit_elapsed = time.monotonic() - leader_exit_started
    time.sleep(1.5)
    if leader_exit_run.returncode == 0:
        problems.append("leader-first exit with live descendants must not pass")
    # The end-to-end path now includes real Git audits before and after the
    # bounded command. The marker below proves that the 1.2 second descendant
    # did not survive; this outer limit only catches a hung integration path
    # and deliberately tolerates loaded Windows CI process startup.
    if leader_exit_elapsed >= 10.0:
        problems.append(
            "leader-first exit did not honor the shared deadline: "
            f"{leader_exit_elapsed:.3f}s"
        )
    if leader_exit_marker.exists():
        problems.append("leader-first exit grandchild escaped tree cleanup")

    if os.name == "nt":
        stress_driver = root / "windows-job-startup-race.py"
        stress_driver.write_text(
            "\n".join(
                [
                    "import importlib.util",
                    "import os",
                    "import pathlib",
                    "import sys",
                    "import time",
                    f"module_path = pathlib.Path({str(deployed / 'bounded_subprocess.py')!r})",
                    "spec = importlib.util.spec_from_file_location("
                    "'deployed_bounded_subprocess_stress', module_path)",
                    "module = importlib.util.module_from_spec(spec)",
                    "sys.modules[spec.name] = module",
                    "spec.loader.exec_module(module)",
                    f"root = pathlib.Path({str(root)!r})",
                    "markers = []",
                    "for index in range(12):",
                    "    marker = root / f'windows-job-race-{index}.txt'",
                    "    markers.append(marker)",
                    "    grandchild = (",
                    "        'import pathlib,time;'",
                    "        'time.sleep(0.35);'",
                    "        f\"pathlib.Path({str(marker)!r}).write_text('escaped',encoding='utf-8')\"",
                    "    )",
                    "    leader = (",
                    "        'import subprocess,sys;'",
                    "        f\"subprocess.Popen([sys.executable,'-c',{grandchild!r}])\"",
                    "    )",
                    "    result = module.run_bounded(",
                    "        [sys.executable, '-c', leader],",
                    "        cwd=root,",
                    "        env=os.environ,",
                    "        timeout_seconds=0.08,",
                    "        max_output_bytes=1024,",
                    "    )",
                    "    if not result.timed_out:",
                    "        raise SystemExit('leader-first stress run did not time out')",
                    "time.sleep(0.55)",
                    "escaped = [str(path) for path in markers if path.exists()]",
                    "if escaped:",
                    "    raise SystemExit('escaped descendants: ' + ', '.join(escaped))",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        startup_race_stress = subprocess.run(
            [sys.executable, str(stress_driver)],
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
        if startup_race_stress.returncode != 0:
            problems.append(
                "Windows suspended-start Job binding stress failed: "
                + (startup_race_stress.stderr or startup_race_stress.stdout).strip()
            )

    dangerous = json.loads(json.dumps(contract))
    dangerous["commands"][0]["argv"] = [
        sys.executable,
        str(root / "verification_fixture.py"),
        "DANGEROUS_OUTPUT",
    ]
    dangerous["commands"][0]["oracle"] = {
        "type": "output_contains",
        "all": ["passed"],
        "none": ["failed", "error", "traceback"],
        "ignore_case": True,
    }
    dangerous_path = root / "dangerous-contract.json"
    dangerous_path.write_text(json.dumps(dangerous), encoding="utf-8")
    dangerous_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(dangerous_path),
            "--repository-root",
            str(root),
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
        dangerous_run.returncode == 0
        or json.loads(dangerous_run.stdout).get("completion_decision") != "partial"
    ):
        problems.append("forbidden output marker must prevent pass")

    invalid_contracts = []
    regex_contract = json.loads(json.dumps(contract))
    regex_contract["commands"][0]["oracle"] = {
        "type": "output_regex",
        "all": [".*"],
    }
    invalid_contracts.append(("regex oracle", regex_contract))
    unknown_top = json.loads(json.dumps(contract))
    unknown_top["caller_result"] = "pass"
    invalid_contracts.append(("unknown top-level field", unknown_top))
    forged_dirty_waiver = json.loads(json.dumps(contract))
    forged_dirty_waiver["dirty_patch_waivers"] = [
        {
            "file": "src/feature.py",
            "decision": "accept_current_content_as_authoritative",
        }
    ]
    invalid_contracts.append(("preloaded dirty patch waiver", forged_dirty_waiver))
    forged_current_fingerprint = json.loads(json.dumps(contract))
    forged_current_fingerprint["current_file_fingerprints"] = {
        "src/feature.py": "f" * 64,
    }
    invalid_contracts.append(
        ("preloaded current file fingerprint", forged_current_fingerprint)
    )
    command_alias = json.loads(json.dumps(contract))
    command_alias["commands"][0]["command"] = command_alias["commands"][0].pop(
        "argv"
    )
    invalid_contracts.append(("command alias", command_alias))
    unknown_command = json.loads(json.dumps(contract))
    unknown_command["commands"][0]["caller_returncode"] = 0
    invalid_contracts.append(("unknown command field", unknown_command))
    null_results = json.loads(json.dumps(contract))
    null_results["command_results"] = None
    null_results["evidence"] = None
    invalid_contracts.append(("null caller results", null_results))
    unknown_criterion = json.loads(json.dumps(contract))
    unknown_criterion["acceptance_criteria"][0]["caller_claim"] = "pass"
    invalid_contracts.append(("unknown criterion field", unknown_criterion))
    numeric_command_id = json.loads(json.dumps(contract))
    numeric_command_id["commands"][0]["id"] = 7
    invalid_contracts.append(("numeric command id", numeric_command_id))
    numeric_evidence_id = json.loads(json.dumps(contract))
    numeric_evidence_id["commands"][0]["evidence_id"] = 8
    invalid_contracts.append(("numeric evidence id", numeric_evidence_id))
    numeric_json_field = json.loads(json.dumps(contract))
    numeric_json_field["commands"][0]["oracle"] = {
        "type": "json_equals",
        "field": 9,
        "expected": "pass",
    }
    invalid_contracts.append(("numeric json field", numeric_json_field))
    empty_criterion_ref = json.loads(json.dumps(contract))
    empty_criterion_ref["acceptance_criteria"][0]["command_ids"] = [""]
    invalid_contracts.append(("empty criterion ref", empty_criterion_ref))
    coverage_bootstrap = json.loads(json.dumps(contract))
    coverage_bootstrap["commands"][0]["argv"] = [
        sys.executable,
        "-m",
        "coverage",
        "run",
        str(root / "verification_fixture.py"),
        "DEPLOYED_PASS",
    ]
    invalid_contracts.append(("coverage bootstrap", coverage_bootstrap))
    for label, value in (
        ("NaN timeout", float("nan")),
        ("positive Infinity timeout", float("inf")),
        ("negative Infinity timeout", float("-inf")),
        ("near-unbounded timeout", 1e100),
    ):
        nonstandard_timeout = json.loads(json.dumps(contract))
        nonstandard_timeout["commands"][0]["timeout_seconds"] = value
        invalid_contracts.append((label, nonstandard_timeout))
    for label, invalid_contract in invalid_contracts:
        invalid_path = root / f"invalid-{label.replace(' ', '-')}.json"
        invalid_path.write_text(json.dumps(invalid_contract), encoding="utf-8")
        invalid_run = subprocess.run(
            [
                sys.executable,
                str(deployed / "foundationctl.py"),
                "verification",
                "run-and-evaluate",
                "--contract",
                str(invalid_path),
                "--repository-root",
                str(root),
                "--cwd",
                str(root),
                "--format",
                "json",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if invalid_run.returncode == 0:
            problems.append(f"{label} must be rejected")
    return problems

def main() -> int:
    source_runtime = (
        Path(__file__).resolve().parents[1]
        / "wuyong-task-wizard"
        / "internal-runtime"
        / "foundation"
        / "assets"
        / "runtime"
    )
    with tempfile.TemporaryDirectory(prefix="verification-deployed-") as temporary:
        problems = check_deployed_copy(source_runtime, Path(temporary))
    if problems:
        print("Verification deployed runtime check: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Verification deployed runtime check: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
