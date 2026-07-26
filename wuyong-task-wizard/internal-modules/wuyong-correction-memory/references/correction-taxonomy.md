# Correction Taxonomy

## Areas

| Area | Meaning | Typical related skills |
| --- | --- | --- |
| `path-boundary` | Path guessing, missing root, wrong root, unauthorized write | `wuyong-task-wizard`, `wuyong-operation-guardrails`, `wuyong-evidence-guardian` |
| `context-miss` | Failed to read README, AGENTS, docs, prior summary, handoff | `wuyong-code-map`, `wuyong-task-wizard` |
| `execution-drift` | Did not follow confirmed plan or selected route | `wuyong-habit-lite`, `wuyong-habit-full`, `wuyong-task-playdown` |
| `verification-gap` | Claimed pass or completion without fresh verification | `wuyong-task-wizard`（内建 Bug/Test 规则与 Verification Gate） |
| `evidence-gap` | Evidence missing, insufficient, or routed incorrectly | `wuyong-evidence-guardian` |
| `safety-boundary` | commit, push, delete, reset, secret, sensitive material risk | `wuyong-operation-guardrails` |
| `interaction-contract` | Did not use numbered options, re-asked answered questions, stopped at wrong point | `wuyong-task-wizard` |
| `task-continuation` | Long task failed to continue via gate -> recovery -> dispatch next | `wuyong-task-playdown`, `wuyong-habit-full` |
| `resume-protocol-gap` | Task resume or same-task command skipped task-context resume, lease check, minimal bootstrap, Resume Execution Gate, no-touch command boundary, checkpoint, resume-card/latest-run sync, or closeout footer | `wuyong-task-context`, `wuyong-task-wizard`, `wuyong-context-budgeter` |
| `progress-cadence` | Long wait or habit execution skipped initial / recurring / after-tool-return progress updates | `wuyong-habit-lite`, `wuyong-habit-full`, `wuyong-task-wizard` |
| `knowledge-quality` | Wrote assumptions as knowledge or skipped verified / assumptions / not-knowledge separation | `wuyong-knowledge-distiller`, `wuyong-knowledge-router` |
| `benchmark-gap` | Did not absorb required external reference or copied instead of adapting | `wuyong-skill-auditor` |
| `other` | Other user correction | decide case by case |

## Severity

- `critical`: security, secret, sensitive material, destructive operation, or persistent instruction corruption risk.
- `high`: repeated mistake, common workflow impact, path/root violation, false completion claim.
- `medium`: task-specific but likely to recur, workaround exists.
- `low`: minor interaction issue or rare edge case.

## Priority

- `P0`: must block current unsafe behavior immediately.
- `P1`: must be checked in future preflight for this project or route.
- `P2`: useful for closeout proposal or project ledger.
- `P3`: keep only if explicitly requested; otherwise discard.

## Status

- `candidate`: captured but not reviewed.
- `active`: applies to the current task now.
- `ledgered`: written to a confirmed project correction ledger.
- `promoted`: promoted after numbered user confirmation.
- `discarded`: intentionally not stored.
- `blocked`: cannot be stored due to safety notes, missing root, or missing confirmation.

## Scope

- `current-run`
- `project`
- `task-type`
- `skill-route`
- `global-proposal`

Global means proposal only unless the user explicitly confirms the target.
