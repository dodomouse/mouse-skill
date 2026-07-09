# PD-E2E-003 needs_user_decision

Validates user-decision pause behavior:

1. A Worker emits a `needs_user_decision` blocker.
2. Supervisor diagnoses the wave and stops automatic progress.
3. Supervisor writes `state/decision_request.md`.
4. `state/final_summary.json` ends as `paused_needs_user_decision`.
