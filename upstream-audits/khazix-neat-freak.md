# Upstream Audit: KKKKhazix/khazix-skills neat-freak

## Source

- Repository: https://github.com/KKKKhazix/khazix-skills
- Skill: neat-freak
- License: MIT
- Local action: Adapt, do not vendor

## Core Ideas

- End-of-session cleanup
- Reconcile project docs with code changes
- Check AGENTS.md / CLAUDE.md
- Check README.md and docs/
- Check agent memory when supported
- Use change impact matrix
- Produce final sync summary

## Why Useful For Wuyong

- Prevents stale docs and stale memory.
- Makes handoff safer.
- Keeps README / docs / AGENTS aligned with implementation.
- Complements evidence guardian, knowledge distiller and knowledge router.
- Fits wizard as a default closeout checkpoint.

## Adoption Decision

ADAPT as internal `wuyong-closeout-sync`.

## What Not To Copy

- Do not vendor upstream SKILL.md.
- Do not copy references verbatim.
- Do not expose `/neat` as public command.
- Do not add a new public menu option.
- Do not make users remember neat-freak or closeout-sync.

## Wuyong Adaptation

- Public entry remains `wuyong-task-wizard`.
- Closeout sync runs by default before final result.
- Default mode is read-only/proposal.
- Actual writes require numbered user confirmation.
- Respect CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT split.
- Restricted material must stay in explicitly authorized paths.
