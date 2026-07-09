# Correction Capture Policy

## Trigger phrases

Chinese triggers:

- 你错了
- 不对
- 不是这个意思
- 不是这样
- 下次不要
- 我之前说过
- 以后不要这样
- 应该是
- 必须
- 不能
- 我偏好
- 又犯了
- 不要再
- 你刚才没有
- 记住
- 这条规则要保存
- 以后遇到这种情况
- 为什么又停下来了
- 不要每次都让我继续

English triggers:

- No, that's wrong
- Actually
- You're wrong
- You're wrong about
- Don't do that again
- Remember this
- Next time

Other clear statements that Codex made an error or must avoid repeating a behavior also trigger capture.

## Capture sequence

1. Update the current understanding first.
2. Do not argue. Acknowledge the correction item and apply it to the current task.
3. Classify the candidate using `correction-taxonomy.md`.
4. Decide whether it applies immediately to the current task.
5. If the correction is safety-boundary or path-boundary, apply the guardrail immediately.
6. Run Skill Defect Assessment: decide whether the correction indicates a `wuyong-*` skill, prompt pack, routing matrix, capability metadata, or deterministic selftest gap.
7. If it is a skill defect candidate, generate an Aiskill Update Suggestion with affected skill, suggested files, selftest gap, validation commands, and confirmation requirement.
8. Search existing correction memory for similar entries before creating a new one.
9. If similar memory exists, update recurrence_count, last_seen, priority, severity, and see_also instead of duplicating.
10. If long-term write is needed, generate a promotion proposal and wait for numbered user confirmation.

## Valid correction candidates

Capture when one or more are true:

- Human explicitly corrected Codex.
- Codex misunderstood the goal and had to redo or rewrite work.
- Codex violated a confirmed instruction, README, AGENTS, routing matrix, path contract, safety notes, or no-touch path.
- Codex repeated a prior mistake.
- Codex claimed completion without fresh verification.
- Codex used the wrong root, guessed a path, or wrote outside allowed scope.
- Codex failed to continue an authorized long task after a checkpoint.
- Codex copied or insufficiently adapted an external benchmark pattern.
- The correction shows that a Wuyong skill rule, prompt pack, routing matrix, capability metadata, or selftest did not prevent a repeatable mistake.

## Not valid correction candidates

Discard or keep only as current task context when:

- The user changed requirements after a correct first implementation.
- The user supplied a normal clarification before implementation.
- The discussion explored alternatives without a wrong action.
- The preference is temporary or task-specific.
- The statement is too vague to produce a future directive.
- The claim is unverified and could become false knowledge.
- The material contains secret, token, cookie, password, private_key, exact credential, or sensitive material source text.

## Future directive quality gate

Every captured correction must produce a future directive that is:

- specific enough to change behavior
- reusable in future sessions
- scoped to a project, task type, skill route, or global Wuyong rule
- backed by user correction or observed rework
- safe to store after redaction

Bad directive:

```text
Be more careful.
```

Good directive:

```text
Before editing a repo-managed skill, verify the allowed paths and registry requirements, then update version and self-test files together.
```

## Skill Defect Assessment

Mark a correction as `skill_defect_candidate` when one or more are true:

- The user says a skill, routing rule, prompt pack, selftest, or capability metadata is missing, wrong, or ambiguous.
- The mistake recurs despite an existing Wuyong rule, which means memory alone is not enough.
- The failure came from wizard route selection, habit startup, correction recall, task-context resume, policy gate, verification gate, evidence routing, closeout sync, or run_all_checks coverage.
- The correction would be better prevented by changing `aiskill` source than by adding another memory entry.

For a skill defect candidate, output Aiskill Update Suggestion:

- `related_skill`
- `suggested_aiskill_changes`
- `selftest_update_needed`
- `selftest_gap`
- `suggested_commands`
- `requires_user_confirmation`

Do not automatically edit `aiskill` from memory capture alone. The suggestion tells the user what to update; real repo edits require the user to ask for that update or confirm numbered options.

## Security and privacy

- Do not write global `~/.codex/AGENTS.md` without explicit numbered authorization.
- Do not write project `AGENTS.md` without explicit numbered authorization.
- Do not write `KNOWLEDGE_ROOT` directly by default.
- Do not write raw evidence to Markdown-only context.
- Redact secrets and sensitive paths from user correction text.
- Sensitive material corrections may only be stored in explicitly authorized roots.
