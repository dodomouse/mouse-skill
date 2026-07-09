# Adoption Matrix: Loop Engineering v260615

| source idea | decision | local change |
| --- | --- | --- |
| Five loop moves | adopt | `wuyong-loop-task` references, `SKILL.md`, contract template and validator fields cover discovery, handoff, verification, persistence and scheduling. |
| Six parts | partial adopt | Docs map Automations, Worktrees, Skills, Connectors, Sub-agents and Memory to aiskill boundaries. |
| Automatic unattended loop | defer | v0.1 only emits `next_action` / `manual_next_run`; no daemon, cron, browser UI or HTTP server. |
| Worktree isolation | declare only | Contract may record `isolation_policy`; real worktree remains workflow-runtime/foundation gated. |
| Trigger skill instead of giant scheduled prompt | adopt | New repo-managed explicit skill is created; no timer prompt or third-party wrapper is vendored. |
| MCP / connector expansion | reject for v0.1 | Record connector needs only; no MCP connector or network behavior is added. |
| Generator/evaluator split | adopt | `loop_task.py` rejects evaluator-role self-grading by generator and done without Verification Gate evidence. |
| Disk memory | adopt | `init-state` writes JSON state and context-safe Markdown summary. |
| Background agents | reject for this skill | Host-mediated worker/verifier evidence remains an external workflow-runtime/foundation responsibility. |
| Human checkpoint | adopt | Contract validation requires review between iterations. |

## Local Skill Decision

Create new repo-managed `wuyong-loop-task` because the work is a distinct explicit facade and contract-builder workflow. Do not merge it into `wuyong-workflow-runtime`, which already owns loop runner/orchestrator behavior and should not absorb the user-facing loop-task design entry.
