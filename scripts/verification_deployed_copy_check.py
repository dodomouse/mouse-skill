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

from verification_gate import trusted_runner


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
    (root / "package-lock.json").write_text("{}\n", encoding="utf-8")
    (root / "snapshots").mkdir()
    (root / "snapshots" / "button.snap").write_text("baseline\n", encoding="utf-8")
    (root / ".gitignore").write_text(
        "codex_context/\ncodex_artifact/\n", encoding="utf-8"
    )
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
    deployed = Path(init_manifest["runtime_code_root"])
    for name in ("scope_guard.py", "git_scope.py"):
        source = source_runtime / name
        target = deployed / name
        if (
            not target.is_file()
            or hashlib.sha256(source.read_bytes()).digest()
            != hashlib.sha256(target.read_bytes()).digest()
        ):
            problems.append(f"initialized runtime {name} hash mismatch")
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
    completed = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(contract_path),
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

    def create_scope_session(expected: list[str]) -> dict:
        scope_contract = {
            "primary_goal": "deployed Scope Guard audit",
            "acceptance": [{"id": "deployed"}],
            "expected_write_paths": expected,
            "no_touch": ["vendor/"],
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
    scoped_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(scoped_path),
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
    if (
        scoped_run.returncode != 0
        or json.loads(scoped_run.stdout).get("completion_decision") != "pass"
    ):
        problems.append("initialized runtime did not enforce and pass real scoped Git diff: " + scoped_run.stdout)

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

    artifact_root = root / "codex_artifact"
    evidence_root = artifact_root / "verification"
    persistent_argv = [
        sys.executable,
        str(deployed / "foundationctl.py"),
        "--artifact-root",
        str(artifact_root),
        "verification",
        "run-and-evaluate",
        "--contract",
        str(contract_path),
        "--repository-root",
        str(root),
        "--cwd",
        str(root),
        "--evidence-root",
        str(evidence_root),
        "--format",
        "json",
    ]
    first = subprocess.run(
        persistent_argv, check=False, capture_output=True, text=True
    )
    second = subprocess.run(
        persistent_argv, check=False, capture_output=True, text=True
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

    escape_marker = root / "timeout-grandchild-escaped.txt"
    grandchild_code = (
        "import pathlib,time;"
        "time.sleep(1.2);"
        f"pathlib.Path({str(escape_marker)!r}).write_text('escaped',encoding='utf-8')"
    )
    timeout_contract = json.loads(json.dumps(contract))
    timeout_contract["commands"][0]["argv"] = [
        sys.executable,
        str(root / "verification_fixture.py"),
        "TIMEOUT",
        grandchild_code,
    ]
    timeout_contract["commands"][0]["timeout_seconds"] = 0.3
    timeout_contract["commands"][0]["oracle"] = {
        "type": "output_contains",
        "all": ["TREE_STARTED"],
    }
    timeout_path = root / "timeout-tree-contract.json"
    timeout_path.write_text(json.dumps(timeout_contract), encoding="utf-8")
    timeout_run = subprocess.run(
        [
            sys.executable,
            str(deployed / "foundationctl.py"),
            "verification",
            "run-and-evaluate",
            "--contract",
            str(timeout_path),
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
        timeout=20,
    )
    time.sleep(1.5)
    if timeout_run.returncode == 0:
        problems.append("timed-out process tree must not pass verification")
    if escape_marker.exists():
        problems.append("timed-out grandchild process escaped tree cleanup")

    leader_exit_marker = root / "leader-exit-grandchild-escaped.txt"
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
    leader_exit_path = root / "leader-exit-tree-contract.json"
    leader_exit_path.write_text(
        json.dumps(leader_exit_contract), encoding="utf-8"
    )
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
            str(root),
            "--cwd",
            str(root),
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
        / "internal-modules"
        / "wuyong-runtime-foundation"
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
