# AGENTS.md

## Repository Role

This is an agent-friendly project repository for `{{PROJECT_NAME}}`.

## First File

Read `README.md` first. Then read this file for execution rules.

## Scope

- project_slug: `{{PROJECT_SLUG}}`
- target_stack: `{{TARGET_STACK}}`

## Allowed Paths

{{ALLOWED_PATHS}}

## No-Touch Paths

{{NO_TOUCH_PATHS}}

## Validation

Use these commands when they match the change scope:

{{VALIDATION_COMMANDS}}

Do not mark partial, blocked, or unverified work as pass.

## Editing Rules

- Keep edits scoped.
- Do not overwrite existing files without explicit confirmation.
- Do not write sensitive credentials or private session material.
- Do not put raw evidence into Markdown context.
- Prefer writer / reviewer flow for meaningful changes.
- Prefer worktree-first changes when multiple agents may work concurrently.

## Git Policy

Default behavior is no commit and no push. Commit, push, and PR creation require explicit user confirmation.
