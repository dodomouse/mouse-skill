# PD-E2E-002 final_blocked

Validates final blocker closure:

1. A Worker emits a blocker with signature `forbidden_path:D:/example-private-workspace/private_project/example-private-client`.
2. The blocker is classified as `final_blocked`.
3. Supervisor runs `final-blocker-audit`.
4. No recovery task or recovery wave is generated.
5. `state/final_summary.json` ends as `completed_with_final_blockers`.
