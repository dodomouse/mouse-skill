# Upstream Audit: addyosmani/agent-skills

Audit date: 2026-05-26

## Source

- Repository: <https://github.com/addyosmani/agent-skills>
- Upstream type: external agent skill pack / engineering workflow skills
- License: MIT
- Reviewed mode: readonly source review and temporary clone outside this repository
- Local action: reference and adapt concepts only; do not vendor

## Observed Useful Patterns

- Lifecycle commands mapped to engineering phases: spec, plan, build, test, review, simplify, ship.
- `using-agent-skills` meta-skill for discovery and routing.
- Skills organized under `skills/` with workflow, verification, red flags, and anti-rationalization content.
- Shared `references/` checklists for testing, security, performance, accessibility, and orchestration patterns.
- Multi-agent personas under `agents/` for code review, test, and security perspectives.
- Lightweight validation script that checks `SKILL.md` frontmatter, required sections, and cross-skill references.
- Tool-specific adapters for Claude Code, Gemini CLI, Cursor, Windsurf, OpenCode, and Copilot while keeping canonical skill content in one place.

## Local Relevance

Useful as an external benchmark for skill lifecycle coverage, quality gates, skill discovery UX, and skill file anatomy.

The concepts overlap with local capabilities including:

- `wuyong-task-wizard`
- `wuyong-hmex-intake`
- `wuyong-vertical-slice-planner`
- `wuyong-task-playdown`
- `wuyong-tdd-slice`
- `wuyong-diagnose-loop`
- `wuyong-bugfix-discipline`
- `wuyong-change-impact-reviewer`
- `wuyong-verification-orchestrator`
- `wuyong-policy-enforcer`
- `wuyong-context-budgeter`
- `wuyong-frontend-business-map`

It should not become a second public entry. Local adoption must preserve the single public entry, `$wuyong-task-wizard`, and the current 8-item task-wizard menu.

## Adoption Decision

Reference only unless a specific local gap is identified. Any local adoption must be rewritten from Wuyong requirements as original `wuyong-*` behavior.

Recommended local adaptations:

- Improve README first-screen navigation with a task-to-menu mapping.
- Strengthen `CUSTOM_SKILL_SPEC.md` with skill anatomy, anti-rationalization, red flags, verification evidence, progressive disclosure, and cross-reference rules.
- Add or extend local validators for dead cross-skill references and trigger/non-trigger coverage if a future task needs it.
- Use specialist persona ideas only as reviewer perspective design, not as public menu items or Supervisor Worker evidence.

## What Not To Copy

- Do not vendor upstream `skills/`, `agents/`, `hooks/`, `scripts/`, plugin metadata, setup docs, or CI workflows.
- Do not add non-`wuyong-*` local skill directories.
- Do not add another public task entry or ninth task-wizard menu item.
- Do not copy upstream prose verbatim into local skills.
- Do not install hooks or alter local agent config without explicit user authorization.
- Do not treat upstream persona fan-out or Claude subagents as local Supervisor Worker Cohort evidence.
- Do not run upstream install, plugin, or hook commands inside this repository as part of normal validation.

## Future Audit Rules

- Re-check upstream license and install instructions before installation.
- Record the reviewed tag or commit if a local implementation is inspired by upstream behavior.
- Keep installation outside this repository unless the user explicitly asks to install.
- If any external code, script, hook, template, package metadata, or long prose excerpt is proposed for import, stop for license, attribution, and no-vendor exception review first.
