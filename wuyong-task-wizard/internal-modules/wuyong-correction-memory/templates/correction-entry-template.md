# Correction Entry

```yaml
correction_id: CORR-YYYYMMDD-NNN
logged_at: YYYY-MM-DDTHH:MM:SSZ
source:
  conversation_ref: current-session | context-file | project-ledger
  captured_by: wuyong-correction-memory
severity: low | medium | high | critical
priority: P0 | P1 | P2 | P3
scope: current-run | project | task-type | skill-route | global-proposal
area: path-boundary | context-miss | execution-drift | verification-gap | evidence-gap | safety-boundary | interaction-contract | task-continuation | resume-protocol-gap | progress-cadence | knowledge-quality | benchmark-gap | other
status: candidate | active | ledgered | promoted | discarded | blocked
boundary_notes: ""
project_slug: ""
task_type: ""
skill_route: ""
fingerprint: ""
redaction_status: sanitized | summary-only | discarded-sensitive
user_correction: ""
what_went_wrong: ""
future_directive: ""
applies_when:
  - ""
avoidance_checklist:
  - ""
related_files:
  - ""
related_skills:
  - ""
tags:
  - ""
see_also:
  - ""
recurrence_count: 1
first_seen: YYYY-MM-DDTHH:MM:SSZ
last_seen: YYYY-MM-DDTHH:MM:SSZ
evidence:
  status: none | summary-only | artifact-link | verified
  links:
    - ""
promotion_candidate:
  target: discard | current-run context | project correction ledger | project AGENTS.md | HOT memory proposal | KNOWLEDGE_ROOT proposal | skill update proposal | routing-matrix update | selftest update
  reason: ""
review_required: true
```

## Notes

- Redact secret, token, cookie, password, private_key, exact credential, and sensitive material raw text.
- Do not mark `evidence.status: verified` unless a fresh verification or explicit user-confirmed source exists.
- If a similar correction exists, update recurrence fields and `see_also` instead of creating a duplicate.
