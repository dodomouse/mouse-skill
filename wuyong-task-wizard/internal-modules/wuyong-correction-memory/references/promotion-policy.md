# Promotion Policy

## Candidate targets

1. `discard`
   - Use for one-off complaints, normal requirement changes, uncertain statements, sensitive raw content, or material without recurrence risk.
2. `current-run context`
   - Use for task-specific correction notes, run summary, handoff, or closeout report.
3. `project correction ledger`
   - Use for project-specific correction memory that should be recalled in future wizard runs.
4. `project AGENTS.md`
   - Use only for short, stable, high-value rules that future Codex sessions must automatically read.
5. `HOT memory proposal`
   - Use for repeated cross-task rules that qualify for `TASK_CONTEXT_ROOT/self-improving/memory.md`; real writes still require confirmation.
6. `KNOWLEDGE_ROOT proposal`
   - Use for long-term Wuyong knowledge proposals. Default is proposal only, not direct write.
7. `skill update proposal`
   - Use when the correction shows a defect in a skill, prompt pack, selftest, or routing matrix.
8. `routing-matrix update`
   - Use when the correction shows lazy-load, Active Route Skills, used evidence, or phase routing is wrong.
9. `selftest update`
   - Use when the correction would have been caught by a deterministic check.

## Promotion gate

Before promotion, confirm:

- The correction describes a real mistake, rework, repeated pattern, or violated confirmed rule.
- The directive is future-facing and reusable.
- Sensitive material is redacted.
- Boundary notes and root governance allow the target.
- The target root has confirmed governance.
- Related evidence exists or the entry is clearly marked review_required.
- Similar entries were checked and linked.
- Recurrence count was checked: `>= 2` creates a project rule candidate; `>= 3` creates a HOT memory candidate.
- Control plane corrections were checked for wizard habit startup, correction memory recall, route skill evidence, verification gate, context resume budget, raw evidence routing, policy gate and change impact coverage.
- Skill Defect Assessment was completed: decide whether memory is enough or whether `aiskill` source should be updated.

## Confirmation requirements

Real writes require numbered user confirmation when target is:

- project `AGENTS.md`
- README
- docs
- `CONTEXT_ROOT`
- `KNOWLEDGE_ROOT`
- any project, private, or global memory file
- global `~/.codex/AGENTS.md`

Without confirmation, output only a proposal.

## Ledger versus knowledge proposal

- A correction ledger records what went wrong and what to avoid in similar future work.
- A knowledge proposal records stable knowledge that can stand outside the incident.
- A correction can be useful without being verified knowledge.
- Unverified correction must not be written as verified knowledge.

## Rejection reasons

Reject promotion when:

- It is a raw complaint without reusable directive.
- It is normal iteration.
- It is too broad and would create confusion.
- It contains secret or sensitive material raw text.
- It conflicts with current README / AGENTS / root governance.
- It is already covered by an existing rule and only needs recurrence_count update.

## Proposal output

Use `templates/correction-promotion-proposal-template.md` and include:

- candidate
- reason
- target
- risk
- boundary_notes
- proposed_text
- rejected_targets
- requires_user_confirmation
- decision_options

Every closeout must also include Correction Improvement Proposal fields:

- correction_candidate
- related_skill
- recurrence_risk
- should_update_skill
- proposed_target
- aiskill_update_suggestion
- user_confirmation_needed

## Aiskill Update Suggestion

When a correction indicates a skill defect, do not stop at storing the correction. Produce a proposal that the user can use to update `aiskill`.

Required fields:

- `related_skill`: the affected `wuyong-*` skill or `review-required`.
- `reason`: why this is a skill source problem rather than only a memory item.
- `suggested_aiskill_changes`: concrete file or behavior changes, such as `SKILL.md`, prompt pack, routing matrix, capability metadata, VERSION / registry, or selftest.
- `selftest_update_needed`: `yes` when the problem could recur without deterministic coverage.
- `selftest_gap`: the missing check or fixture.
- `suggested_commands`: verification commands to run after the update.
- `requires_user_confirmation`: true before any real write to repo-managed skill source.

Default target is proposal-only. The user may then ask Codex to update `aiskill`; until then, the correction remains captured and the suggestion remains a proposal.
