# CLAUDE.md

## Read Order

Read `README.md` first, then `CLAUDE.md`, then `AGENTS.md` when execution constraints are needed.

## Working Mode

- Keep context short and load files on demand.
- Plan before editing.
- Confirm scope, allowed paths, no-touch paths, and validation commands before scaffold or code changes.
- Do not auto commit.
- Do not auto push.
- Do not create a PR by default.

## Project

- project_slug: `{{PROJECT_SLUG}}`
- target_stack: `{{TARGET_STACK}}`

## Allowed Paths

{{ALLOWED_PATHS}}

## No-Touch Paths

{{NO_TOUCH_PATHS}}

## Validation Commands

{{VALIDATION_COMMANDS}}

## Completion

Completion responses must list actual validation commands and results. If validation was not run, state `unverified`.
