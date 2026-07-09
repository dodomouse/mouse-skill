# Wuyong Loop Task Skill Implementation Report

## Status

- implementation_status: complete
- branch: `version/V8.2`
- start_worktree_status: clean
- end_commit_status: not committed
- end_push_status: not pushed
- communication_artifact_gate: reviewable summary only; no raw logs or long PDF excerpts pasted

## Changed Files

New skill:

- `wuyong-loop-task/SKILL.md`
- `wuyong-loop-task/VERSION`
- `wuyong-loop-task/skill.capability.json`
- `wuyong-loop-task/README.md`
- `wuyong-loop-task/references/loop-engineering-principles.md`
- `wuyong-loop-task/references/loop-task-contract.md`
- `wuyong-loop-task/references/maker-checker-verification.md`
- `wuyong-loop-task/references/scheduling-budget-and-stop-rules.md`
- `wuyong-loop-task/references/workflow-runtime-integration.md`
- `wuyong-loop-task/templates/loop-task-contract.json`
- `wuyong-loop-task/templates/loop-state.json`
- `wuyong-loop-task/templates/iteration-plan.md`
- `wuyong-loop-task/templates/worker-result.json`
- `wuyong-loop-task/templates/evaluator-result.json`
- `wuyong-loop-task/templates/loop-closeout.md`
- `wuyong-loop-task/scripts/loop_task.py`
- `wuyong-loop-task/scripts/self-test.sh`
- `wuyong-loop-task/scripts/self-test.ps1`
- `wuyong-loop-task/selftests/valid-loop-task-contract.json`
- `wuyong-loop-task/selftests/invalid-no-evaluator.json`
- `wuyong-loop-task/selftests/invalid-auto-execution.json`
- `wuyong-loop-task/selftests/invalid-no-budget.json`
- `wuyong-loop-task/selftests/valid-worker-result.json`
- `wuyong-loop-task/selftests/invalid-worker-self-graded-done.json`

No-vendor intake:

- `upstream-audits/loop-engineering-v260615/source-card.md`
- `upstream-audits/loop-engineering-v260615/claim-map.md`
- `upstream-audits/loop-engineering-v260615/adoption-matrix.md`

Registry and docs:

- `wuyong-skill-versions.md`
- `registry/wuyong-skill-capabilities.json`
- `scripts/skill_capability_lib.py`
- `README.md`
- `WUYONG_SKILL_CLUSTER.md`
- `RELEASE_NOTES_V8.2.md`
- `skill-map.md`
- `wuyong-task-wizard/references/internal-skill-coverage.md`
- `wuyong-task-wizard/skill.capability.json`

## Why New Skill

`wuyong-workflow-runtime` already owns loop skeleton execution, loop state machine commands, host-mediated delegation packets and verification handoff. `wuyong-loop-task` is separate because the requested surface is an explicit skill-level facade for loop task design: intake, contract, state seed, templates, validator and guidance. This keeps runner behavior in workflow-runtime and avoids turning workflow-runtime into a user-facing loop design prompt bundle.

## Explicit Activation

Allowed explicit forms:

- `$wuyong-loop-task`
- `使用 $wuyong-loop-task`
- `使用 wuyong-loop-task`
- `把这个任务设计成 loop task`

Non-triggering cases remain ordinary task-wizard routes: normal large tasks, one-shot bugfixes, vague auto-loop requests and single workflow-runtime executions. `wuyong-loop-task` is registered with `public_entry=false`, `public_menu_visible=false`, and no `wizard_branches`.

## No-Vendor Intake

The user-provided PDF at `/Users/wuyong/Downloads/Loop-Engineering橙皮书-v260615.pdf` was accessible locally. Intake artifacts record metadata, summaries, claim map and adoption decisions only. The PDF was not copied into the repo, no long passages were copied, and no third-party prompt / hook / wrapper / template was vendored.

## Loop Model Landing

Five actions:

- discovery: `discovery_sources`, `triage_policy`, `next_slice_selector`
- handoff: `work_units`, `worker_prompt_template`, expected result paths
- verification: evaluator/verifier fields, verification ladder, maker/checker separation
- persistence: `loop_state.json`, `loop_state.md`, iteration ledger, artifact links
- scheduling: `next_action` and `manual_next_run`; no automatic background execution

Six parts:

- Automations: explicit-call v0.1 only
- Worktrees: declaration only; real creation stays foundation-gated
- Skills: repo-managed skill replaces brittle timer prompt walls
- Connectors: recorded as needs, not implemented
- Sub-agents: generator and evaluator separated
- Memory: state summaries and artifact links only; raw evidence stays in artifact root

## Maker / Checker

`loop_task.py` validates that worker results include `runtime_agent_id` or `spawn_call_id`, `work_unit_id`, `status`, and evidence for `status=done`. It rejects generator self-grading through the evaluator role, `self_graded_done=true`, `completion_decision=done` without Verification Gate evidence, and `verified_completion=true` without Verification Gate evidence.

## Boundaries

- task-wizard: remains the only default public task entry; no menu item added.
- workflow-runtime: remains loop runner/orchestrator owner; this skill only builds facade contract/state and handoff.
- habit: remains canonical concurrency/evidence lifecycle owner; this skill only declares maker/checker roles.
- runtime foundation: remains gated runtime core/spawn/worktree/cache primitive layer.
- git: no commit, no push, no force push.

## Capability And Registry

- `wuyong-loop-task` added to `wuyong-skill-versions.md` with version `0.1`.
- discoverable skill count updated from 12 to 13.
- `DIRECT_ACTIVATION_ALLOWED` updated for `wuyong-loop-task`.
- `registry/wuyong-skill-capabilities.json` regenerated.
- `wuyong-task-wizard/skill.capability.json` sync hash updated because `internal-skill-coverage.md` now references the new discoverable skill.
- `skill-map.md` updated because `wuyong_skill_versions.py verify` requires the inventory to match the registry.

## Validation

- `bash wuyong-loop-task/scripts/self-test.sh`: PASS; invalid contract/result fixtures failed as expected.
- `python3 scripts/sync_skill_capabilities.py --skill wuyong-loop-task --check`: PASS.
- `python3 scripts/sync_skill_capabilities.py --check`: PASS for 13 skills.
- `python3 scripts/validate_skill_capabilities.py`: PASS.
- `python3 scripts/build_skill_capability_registry.py --check`: PASS.
- `python3 scripts/wuyong_skill_versions.py verify`: OK.
- `python3 scripts/validate_skills.py`: WARN only; no errors. Warnings are PowerShell unavailable plus long description notices, including the prompt-required `wuyong-loop-task` description.
- `python3 scripts/run_discoverable_skill_source_selftest.py`: PASS.
- `python3 scripts/run_workflow_runtime_release_readiness.py`: PASS after replacing a concrete trigger-eval project name with a generic sample.
- `python3 scripts/run_all_checks.py --mode quick --format json --summary-only`: PASS, 60/60.
- `git diff --check`: PASS.

## Not Covered

- Windows PowerShell self-test was not run because neither `pwsh` nor `powershell` is available in this macOS environment.
- No real worker, verifier, worktree, workflowd, commit, push or PR execution was attempted. This is intentional for v0.1.

## Commit / Push

- commit: not done
- push: not done
