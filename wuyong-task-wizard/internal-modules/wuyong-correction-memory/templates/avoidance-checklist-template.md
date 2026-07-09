# Avoidance Checklist

```yaml
relevant_corrections:
  - correction_id: ""
    area: ""
    priority: ""
    summary: ""
active_directives:
  - ""
blocked_behaviors:
  - ""
current_task_checks:
  - ""
root_layout_checks:
  - ""
verification_checks:
  - ""
closeout_checks:
  - ""
recurrence_risk:
  level: none | low | medium | high | critical
  reason: ""
```

## Required output behavior

- If no relevant correction memory exists, write `relevant_corrections: none found`.
- Do not invent correction IDs.
- Do not skip current README / AGENTS / root layout checks because this checklist exists.
- Carry high-risk items into Task Wizard Output as active guardrails.
