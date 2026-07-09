# Loop Engineering Principles

This reference records local no-vendor adoption of Loop Engineering ideas. It paraphrases the provided PDF and does not copy long source passages.

## Five Moves

| Move | Local landing |
| --- | --- |
| discovery | `discovery_sources`, `triage_policy`, `next_slice_selector` |
| handoff | `work_units`, `worker_prompt_template`, host-mediated result path |
| verification | `evaluator`, `verifier`, `verification_ladder`, maker/checker separation |
| persistence | `loop_state.json`, `loop_state.md`, iteration ledger, artifact links |
| scheduling | `next_action`, `manual_next_run`; no automatic background scheduling in v0.1 |

## Six Parts

| Part | v0.1 implementation strategy |
| --- | --- |
| Automations | Explicit call only; generate next action and manual/host scheduling packet. |
| Worktrees | Do not create worktrees; contract may declare `isolation_policy`; real worktree use stays gated by workflow-runtime/foundation. |
| Skills | This skill is the reusable facade; do not paste a large prompt into a timer. |
| Connectors | Record connector needs only; do not add MCP connectors. |
| Sub-agents | Separate maker and checker roles; generator output cannot self-grade as done. |
| Memory | Persist state summaries and artifact links; raw evidence stays in `ARTIFACT_ROOT`. |

## Local Adoption Rules

- Adopt explicit loop task design when a task needs repeated discovery, handoff, verification, persistence and next-run decisions.
- Reject automatic execution without contract, budget, human checkpoint and evidence gates.
- Keep workflow execution delegated to `wuyong-workflow-runtime` and runtime foundation.
- Keep human ownership: the engineer remains responsible for scope, stop rules, verification and publish decisions.
