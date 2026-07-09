# {{PROJECT_NAME}}

This repository is intended to be maintained by humans and AI agents together.

## First File To Read

Start with this `README.md`. It explains the project goal, current status, public entry points, and where agents should look before changing files.

## Project Profile

- project_slug: `{{PROJECT_SLUG}}`
- target_stack: `{{TARGET_STACK}}`
- profile: `project.agent-profile.json`

## Agent Workflow

- Read `README.md`, then `AGENTS.md`.
- Use `CLAUDE.md` when working through Claude Code.
- Prefer read-only analysis until paths, scope, no-touch paths, and validation commands are confirmed.
- Use a writer / reviewer split for non-trivial changes.
- Prefer worktree-first changes for concurrent agent work.
- Do not commit or push by default.
- Do not create a PR by default.

## Allowed Paths

{{ALLOWED_PATHS}}

## No-Touch Paths

{{NO_TOUCH_PATHS}}

## Validation Commands

{{VALIDATION_COMMANDS}}

## Evidence Policy

Raw logs, terminal transcripts, screenshots, traces, JSON dumps, generated binaries, and other raw evidence do not belong in Markdown context. Store raw evidence in an artifact directory and link summaries from Markdown.

## First Vertical Slice

1. Confirm the project goal and target stack.
2. Implement the smallest end-to-end slice under allowed paths.
3. Add or update one validation command.
4. Record the decision in `docs/DECISIONS.md`.
5. Run validation and summarize the result.
