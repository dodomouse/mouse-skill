# Correction Promotion Proposal

```yaml
candidate:
  correction_id: ""
  summary: ""
reason: ""
target: discard | current-run context | project correction ledger | project AGENTS.md | HOT memory proposal | KNOWLEDGE_ROOT proposal | skill update proposal | routing-matrix update | selftest update
risk:
  data_leak: low | medium | high
  overgeneralization: low | medium | high
  prompt_injection: low | medium | high
boundary_notes: ""
proposed_text: |
  ""
rejected_targets:
  - target: ""
    reason: ""
requires_user_confirmation: true
decision_options:
  - "1. 只保留当前运行报告，不写长期 memory"
  - "2. 允许写入项目 correction ledger"
  - "3. 只生成 project AGENTS.md / docs / KNOWLEDGE_ROOT proposal"
  - "4. 丢弃该 correction candidate"
```

## Confirmation rule

Any real write to project `AGENTS.md`, README, docs, `CONTEXT_ROOT`, `KNOWLEDGE_ROOT`, project memory, private memory, or global `~/.codex/AGENTS.md` requires numbered user confirmation.

# Correction Improvement Proposal

```json
{
  "correction_candidate": "",
  "related_skill": "",
  "recurrence_risk": "low | medium | high",
  "should_update_skill": "no | proposal-only | yes",
  "proposed_target": "current-run context | project correction ledger | AGENTS.md proposal | KNOWLEDGE_ROOT proposal | skill update proposal | routing-matrix update | selftest update",
  "skill_defect_assessment": {
    "is_skill_defect_candidate": "yes | no | review-required",
    "reason": "",
    "related_skill": "",
    "selftest_update_needed": "yes | no"
  },
  "aiskill_update_suggestion": {
    "status": "recommended | not-needed",
    "related_skill": "",
    "suggested_aiskill_changes": [],
    "selftest_gap": "",
    "suggested_commands": [],
    "requires_user_confirmation": true
  },
  "user_confirmation_needed": true
}
```

## Control Plane Escalation Rule

If the correction exposes a rule defect such as wizard habit not started, missing correction memory, missing route skill, claiming completion without verification, heavy context resume, raw evidence routing error, over-permission, missing Policy Decision, missing Runtime Trace, missing Verification Gate, or missing Change Impact Review, create a skill update proposal, routing-matrix update proposal, or selftest update proposal.

## Aiskill Update Suggestion Rule

If the correction points to a `wuyong-*` skill defect, prompt pack gap, routing inconsistency, capability metadata drift, or missing deterministic selftest, include a concrete Aiskill Update Suggestion. The suggestion tells the user what to update in `aiskill`; it does not authorize automatic repository edits by itself.
