# Maker / Checker Verification

`wuyong-loop-task` treats generator output as evidence input, not as completion authority.

## Roles

- Generator / maker: produces candidate implementation, analysis or artifact.
- Evaluator / checker: independently challenges the generator result.
- Verifier: checks evidence, commands, path boundary and stop / done criteria.
- Human checkpoint: decides whether to continue, stop, expand budget or publish.

## Result Rules

- Worker result requires `runtime_agent_id` or `spawn_call_id`.
- Worker result requires `work_unit_id` and `status`.
- `status=done` requires artifact or source evidence links.
- `completion_decision=done` requires Verification Gate evidence; otherwise the loop decision is `unverified`.
- A result produced by `generator` cannot use the evaluator role to self-grade.
- Same-session role play or checklist output does not count as independent evaluator evidence.

## Evaluation Output

Allowed `completion_decision_candidate` values:

- `continue`
- `blocked`
- `unverified`
- `needs_human_decision`
- `max_iterations`

The evaluator may recommend `stop`, but final loop done still requires Verification Gate.
