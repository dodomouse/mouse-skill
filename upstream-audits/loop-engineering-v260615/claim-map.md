# Claim Map: Loop Engineering v260615

## Claims

| claim_id | claim summary | local interpretation | evidence status |
| --- | --- | --- | --- |
| LE-01 | Loop Engineering concerns systems that repeatedly prompt and coordinate agents, not single prompts. | `wuyong-loop-task` should be a task facade and contract builder, not another one-shot prompt. | source-summary |
| LE-02 | A useful loop can be decomposed into discovery, handoff, verification, persistence and scheduling. | The new skill should encode these five moves in docs, contract fields and state transitions. | source-summary |
| LE-03 | Automations make a loop repeat, but automation without gates can repeat mistakes. | v0.1 should stay explicit-call/manual-next-run and avoid background execution. | source-summary |
| LE-04 | Worktrees isolate parallel agent work, but creating them is an execution/runtime concern. | The contract may declare isolation policy; actual worktree creation remains workflow-runtime/foundation gated. | source-summary |
| LE-05 | Skills keep reusable project knowledge out of brittle timer prompts. | A repo-managed `wuyong-loop-task` skill is appropriate instead of pasting long loop instructions into schedules. | source-summary |
| LE-06 | Connectors expand discovery and persistence scope. | v0.1 records connector needs only and does not add MCP connectors. | source-summary |
| LE-07 | Generator and evaluator should be structurally separated. | Validator must reject generator self-grading as done and require independent evaluator/verifier. | source-summary |
| LE-08 | Durable memory should live on disk, not only in model context. | Use `loop_state.json` / `loop_state.md`, iteration ledger and artifact links. Raw evidence stays in artifact root. | source-summary |
| LE-09 | Stop conditions need a checker that can say no. | Done cannot be promoted from worker status; it needs Verification Gate evidence. | source-summary |
| LE-10 | Human engineering ownership remains necessary even with loops. | Human checkpoint is required between iterations and publish actions remain outside this skill. | source-summary |

## Evidence Notes

The PDF was accessible locally and summarized with `pypdf`. This claim map intentionally avoids long excerpts and treats the source as design inspiration, not executable specification.
