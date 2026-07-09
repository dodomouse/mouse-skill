# PD-E2E-001 recovery_wave

Validates the automatic recovery loop:

1. T001 through T006 are created as the initial serial chain.
2. T003 first fails because `workspace/config/build-profile.json` is missing.
3. Supervisor creates `wave_002_recovery` with repair task `R002-001`.
4. Repair creates the missing build profile.
5. Supervisor creates `wave_003_rerun` and reruns T003 through T006.
6. T006 is validly skipped because `publish=false`.
7. `state/final_summary.json` ends as `completed_success`.
