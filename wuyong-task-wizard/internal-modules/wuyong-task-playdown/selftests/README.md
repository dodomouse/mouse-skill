# wuyong-task-playdown selftests

These E2E selftests validate the Recovery-Aware Serial Task Orchestrator flow in a temporary workspace.

Run:

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/run_selftests.py --case all
python3 wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/assert_selftests.py --case all
```

Cases:

- `PD-E2E-001 recovery_wave`: initial serial chain, recoverable T003 blocker, recovery wave, rerun wave, and `completed_success`.
- `PD-E2E-002 final_blocked`: audited final blocker with no recovery task and `completed_with_final_blockers`.
- `PD-E2E-003 needs_user_decision`: decision blocker, paused execution, `decision_request.md`, and `paused_needs_user_decision`.

Generated artifacts are written under `selftests/_artifacts/` unless `--workspace-root` is provided.
