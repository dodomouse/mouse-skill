# Upstream Audit: mattpocock/skills

Audit date: 2026-04-29

## Source

- GitHub: https://github.com/mattpocock/skills
- Search index snapshot: https://context7.com/mattpocock/skills

## Status

Do not vendor upstream source into this repository.

This repository should only keep audit notes, source links, install commands, and local adoption decisions. Any future adoption must either install from the upstream source or create an original `wuyong-*` skill that implements a local workflow without copying upstream prose or code.

## Observed Useful Patterns

- Small task-specific skill folders.
- Skill names tied to concrete workflows.
- Install-by-reference workflow instead of repository vendoring.
- Practical examples and validation commands inside the skill body.

## Local Relevance

Useful as an external reference for skill shape and narrow workflow design. Not a direct source for local Wuyong skills.

## Adoption Rules

- Link to upstream instead of copying.
- Re-audit license and installation instructions before using an upstream skill.
- If a Wuyong skill is inspired by upstream behavior, write it from local requirements and cite the upstream audit in the rationale.
