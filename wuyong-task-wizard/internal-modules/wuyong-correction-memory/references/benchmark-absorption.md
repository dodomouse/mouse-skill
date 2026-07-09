# Benchmark Absorption

This file records what was borrowed as design pattern, what was adapted into Wuyong conventions, and what was explicitly rejected. It is not a vendored copy of any external skill.

## self-improvement borrowed patterns

Sources:

- self-improvement / self-improving-agent by pskoett / peterskoett: <https://github.com/peterskoett/self-improving-agent>
- OpenClaw mirror page: <https://github.com/openclaw/skills/tree/main/skills/pskoett/self-improving-agent>
- Marketplace listing: <https://claudemarketplaces.com/skills/pskoett/self-improving-agent/self-improvement>

Borrowed ideas:

- Maintain a lightweight ledger of learnings, errors, and feature request candidates.
- Treat direct user correction as a `correction` learning.
- Keep structured fields such as ID, logged timestamp, priority, status, area, summary, details, suggested action, metadata, related files, tags, and see also.
- Link similar entries instead of creating duplicates.
- Increase priority when the same pattern recurs.
- Review relevant learnings before major tasks.
- Promote broadly applicable lessons to project memory only after review.
- Mention hook reminders as optional, not mandatory.

## extract-learnings borrowed patterns

Source:

- extract-learnings by hmps: <https://smithery.ai/skills/hmps/extract-learnings>

Borrowed ideas:

- Extract only from real mistakes, corrections, rework, repeated errors, or violations of established patterns.
- Ignore normal iteration, requirements evolution, expected clarification, and things done correctly the first time.
- Ask whether the agent was corrected or whether the work simply evolved.
- Convert each valid learning into a future directive, not a generic session summary.
- Keep confidence and skipped-item reasoning visible.

## Optional references

- failure-memory-log: <https://playbooks.com/skills/openclaw/skills/failure-memory-log>
- memory-protocol: <https://explainx.ai/skills/jwilger/agent-skills/memory-protocol>
- Reflect MCP: <https://mcpmarket.com/server/reflect>

These references are optional. If a future session cannot access them, mark the reference unavailable and continue with the local Wuyong implementation.

## Wuyong adaptations

Wuyong adaptation summary: external learning-ledger ideas are converted into Wuyong root layout, task-wizard preflight recall, closeout-sync confirmation, and knowledge proposal gates.

- Replace `.learnings/` default paths with Wuyong root layout routing:
  - current-run context for task summaries and handoff notes
  - project correction ledger for project-specific correction entries
  - project `AGENTS.md` proposal for short durable rules
  - `KNOWLEDGE_ROOT` proposal for long-term knowledge, never direct by default
  - skill update proposal when a correction exposes a skill or routing defect
- Use `wuyong-task-wizard` internal preflight recall instead of forced hooks.
- Use `wuyong-knowledge-router` to decide context, artifact, knowledge proposal, discard, or blocked.
- Use `wuyong-knowledge-distiller` to preserve verified / assumptions / not-knowledge separation.
- Use `wuyong-closeout-sync` as the confirmation gate before real memory or docs writes.
- Add Chinese correction triggers and Wuyong-specific categories such as path-boundary, context-miss, task-continuation, knowledge-quality, and benchmark-gap.
- Generate Avoidance Checklist before planning, execution, verification, and closeout.

## Explicitly rejected external assumptions

- No third-party source code is copied into this repository.
- No OpenClaw-only workspace path is required.
- No mandatory `.learnings/` directory is created.
- No non-Wuyong skill name is added as repo-managed source.
- No global memory write is performed without user confirmation.
- No autonomous promotion to `AGENTS.md`, `CLAUDE.md`, Copilot instructions, global config, or `KNOWLEDGE_ROOT`.
- No forced hook installation.
- No broad prompt or shell-output surveillance.
- No raw command output, transcript, secret, token, cookie, password, private_key, or sensitive material content is written into correction memory.

## No-vendor compliance notes

no-vendor compliance means external skills stay as references and installation links only.

- External references remain in `EXTERNAL_SKILLS.md` as links and installation commands only.
- This directory contains only Wuyong-authored policy, templates, scripts, and synthetic selftest cases.
- Any future update must preserve the rule that external internet skills are benchmark inputs, not vendored source.

## Mapping table

| External pattern | Wuyong target |
| --- | --- |
| self-improvement `.learnings/LEARNINGS.md` | Wuyong correction entry / project correction ledger |
| self-improvement `.learnings/ERRORS.md` | Optional error candidate, not primary scope |
| self-improvement `.learnings/FEATURE_REQUESTS.md` | Optional feature request candidate |
| self-improvement promotion to `AGENTS.md` / `CLAUDE.md` | Wuyong promotion proposal with numbered confirmation |
| self-improvement hook reminder | Wuyong task-wizard preflight recall |
| extract-learnings future directive | Wuyong `future_directive` field |

## Benchmark absorption plan

| External pattern | Source skill | Borrowed idea | Wuyong adaptation | Rejected / not copied reason | Target file in aiskill |
| --- | --- | --- | --- | --- | --- |
| Learning ledger | self-improvement | Log corrections, failures, and feature requests by type | Correction memory is primary; errors/features are optional candidates | Do not force `.learnings/` or copy source | `SKILL.md`, `correction-capture-policy.md` |
| Structured entry | self-improvement | ID, timestamp, priority, status, area, details, action, metadata, related files, tags, see also | Wuyong correction entry fields with safety notes, recurrence, evidence, promotion gate | Do not copy template text | `correction-entry-template.md` |
| Correction triggers | self-improvement | User correction creates correction learning | Add Chinese and English triggers tied to Wuyong failure categories | No hook-based silent logging | `correction-capture-policy.md` |
| Promotion | self-improvement | Promote broadly useful learning to project memory | Proposal-only path through closeout-sync and numbered confirmation | Reject aggressive autonomous promotion | `promotion-policy.md`, `agent-memory-policy.md` |
| Duplicate / recurrence | self-improvement | Link similar entries and bump priority | Use `see_also`, `recurrence_count`, `first_seen`, `last_seen`, priority bump | Avoid duplicate rule spam | `correction-entry-template.md`, `recall-policy.md` |
| Review before major task | self-improvement | Review learnings before important work | Wizard preflight recall for every branch | Memory never replaces README / AGENTS / root detection | `wuyong-task-wizard/SKILL.md`, `routing-matrix.md` |
| Learning quality gate | extract-learnings | Only extract real corrections and rework | Capture only reusable, verifiable future directives | Do not turn work summaries into memory | `correction-capture-policy.md`, `promotion-policy.md` |
