# Upstream Audit: forrestchang/andrej-karpathy-skills

## Source

- Repository: https://github.com/forrestchang/andrej-karpathy-skills
- Upstream type: CLAUDE.md / Claude Code skill guidelines
- License: MIT
- Local action: Adapt, do not vendor

## Core Ideas

- Think Before Coding
- Simplicity First
- Surgical Changes
- Goal-Driven Execution

## Why Useful For Wuyong

- Prevents silent assumptions.
- Prevents over-engineering.
- Prevents drive-by refactoring.
- Turns bug fix into reproducible and verifiable goal.

## Adoption Decision

ADAPT as `wuyong-bugfix-discipline`.

## What Not To Copy

- Do not vendor upstream CLAUDE.md.
- Do not copy EXAMPLES.md verbatim.
- Do not install Claude plugin.
- Do not add non-wuyong skill source directories.

## Wuyong Adaptation

- Combine with `wuyong-diagnose-loop`.
- Combine with `wuyong-tdd-slice`.
- Combine with `wuyong-operation-guardrails`.
- Combine with `wuyong-evidence-guardian`.
