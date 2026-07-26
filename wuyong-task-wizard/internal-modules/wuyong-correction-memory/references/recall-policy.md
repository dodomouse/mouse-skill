# Recall Policy

## When to recall

`wuyong-task-wizard` must perform correction memory recall before:

- initial task execution after startup preflight
- planning a small task, bugfix, code analysis, long task, or takeover
- writing any root, README, AGENTS.md, docs, or knowledge proposal
- full execution or playdown formal execution
- verification and completion claims
- closeout sync

## What to search

Search only relevant and permitted sources:

- `TASK_CONTEXT_ROOT/self-improving/memory.md` HOT memory
- `TASK_CONTEXT_ROOT/self-improving/projects/<project>.md` WARM project memory
- `TASK_CONTEXT_ROOT/self-improving/domains/<domain>.md` WARM domain memory
- recent high priority entries in `TASK_CONTEXT_ROOT/self-improving/corrections.md`
- recent unresolved / recurring entries in `TASK_CONTEXT_ROOT/self-improving/errors.md`
- current-run correction candidates
- project correction ledger, if present and authorized
- project `AGENTS.md` rules, if present
- `CONTEXT_ROOT` task summary / handoff, if current task roots are confirmed
- `KNOWLEDGE_ROOT` proposals, if root governance allows read

Do not invent memory. If no relevant correction exists, report `none found`.
Do not load `TASK_CONTEXT_ROOT/self-improving/archive/` during ordinary preflight.

## Required filters

Filter by:

- project_slug
- task_id / task type
- skill route
- boundary_notes
- area / taxonomy
- related files
- status
- recurrence risk

## Branch-specific recall

- All branches: recall preflight correction memory before execution.
- Bugfix: recall `verification-gap`, `evidence-gap`, `root-cause`, `regression-test`, and `safety-boundary`.
- Long task / playdown / full execution: recall `task-continuation`, `execution-drift`, `path-boundary`, and `verification-gap`.
- Takeover: recall `path-boundary`, `context-miss`, `safety-boundary`, and `knowledge-quality`.
- Root writes: recall `path-boundary`, `evidence-gap`, `safety-boundary`, and `sensitive material` related corrections.

## Active guardrails

High-risk corrections must appear in Task Wizard Output as active guardrails:

- path guessing
- root missing or unverified
- unauthorized writes
- sensitive material routed to unauthorized roots
- commit / push / delete / reset without authorization
- unverified completion claims
- raw evidence written into Markdown-only context
- long task stopping after a checkpoint without a blocker

## Self-Improving Preflight Output

Every wizard start, resume, and same-task command preflight should produce a short self-improving summary:

```text
[SELF-IMPROVING][PREFLIGHT]
Loaded:
- HOT memory: <n> rules
- Project memory: <project>, <n> rules
- Recent corrections: <n>
- Unresolved errors: <n>

Must obey:
1. ...
```

The summary must list loaded files and reasons. If a WARM file is absent, report zero rules instead of scanning unrelated directories. COLD archive remains unloaded unless the user explicitly asks to trace historical memory.

## Avoidance Checklist generation

Use `templates/avoidance-checklist-template.md` and include:

- relevant_corrections
- active_directives
- blocked_behaviors
- current_task_checks
- root_layout_checks
- verification_checks
- closeout_checks
- recurrence_risk

## Non-bypass rules

- Correction memory does not replace reading current README / AGENTS / docs.
- Correction memory does not replace Root Layout Detection.
- Correction memory does not override the latest explicit user instruction.
- Correction memory does not authorize writes.
- Correction memory does not convert assumptions into verified knowledge.
