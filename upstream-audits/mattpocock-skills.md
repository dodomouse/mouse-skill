# Upstream Audit: mattpocock/skills

Audit date: 2026-08-12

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

## Context / Invocation / Prompt Governance decision

Reviewed `writing-for-agents/SKILL.md`, `SKILL-MECHANICS.md`, repository `CONTEXT.md`, and `ask-matt/SKILL.md` as design inputs only.

Locally adopted principles:

- measure always-loaded and conditional context separately;
- a Context Pointer names its target and the branch that loads it;
- user entry and model discovery are independent, and model-facing description has catalog context cost;
- use stable leading words with one vocabulary owner instead of repeated definitions;
- treat registry, config, filesystem, Git and executable probes as environment facts; copied prose is a cache;
- classify generic cognitive instructions as no-op candidates while preserving authorization, evidence, path and state invariants;
- generate a small Business Map language pack instead of a second knowledge base.

Not adopted: upstream source/framework syntax, router menus, cognitive TDD/debug/review/spec/planning Skill chains, hand-maintained Business `CONTEXT.md`, or subjective effectiveness metrics without baseline/treatment evidence. Local deterministic owners are the capability schema, existing Skill Maintenance, `scripts/context_governance.py`, pointer/vocabulary registries, validators/selftests, and Business Map projection scripts.
