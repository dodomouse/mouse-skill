# Upstream Audit: TACO Observational Context Compression

## Audit Metadata

- Audit date: 2026-05-08
- Source repo: <https://github.com/multimodal-art-projection/TACO>
- Upstream commit reviewed: `2b048988e77ea67e6165450c97ebe66ce23a033f`
- Paper: <https://arxiv.org/abs/2604.19572>
- License: Apache-2.0
- Local adoption: observational context compression for Wuyong Skill Cluster

## No-Vendor Decision

Do not vendor the TACO repository. Do not copy Harbor, Terminus, upstream Python modules, package metadata, locks or framework directories into `aiskill`.

The local implementation must remain:

- deterministic
- standard-library only
- offline
- compatible with `CONTEXT_ROOT` Markdown-only and `ARTIFACT_ROOT` raw evidence boundaries
- proposal-first for durable rule persistence

## Adopted Concepts

- Safe output filter chain.
- Compression rule schema.
- Seed rules.
- Explicit compression feedback.
- Uncovered big output signal.
- Confidence and complaint counters.
- Event log for compression decisions.

## Rejected / Deferred

- Harbor / Terminus framework.
- Online LLM planner in deterministic CI.
- Online LLM rule evolver during default checks.
- Raw log in Markdown context.
- Global mutable upstream-style cache without user-approved persistence.

## Affected Local Files And Skills

- `scripts/context_observation_compressor.py`
- `scripts/run_context_observation_compressor_selftest.py`
- `templates/context-compression-rule/`
- `external-projects/`
- `wuyong-task-wizard`
- `wuyong-closeout-sync`
- `wuyong-evidence-guardian`
- `wuyong-knowledge-router`
- `wuyong-task-playdown`
- `scripts/audit_skill_cluster.py`
- `scripts/run_all_checks.py`

## Future Update Process

1. Review upstream README and compression module before changing local rules.
2. Record upstream commit/date and concept changes in this audit.
3. Keep local rules conservative: first/last preservation, keep patterns before strip patterns, preserve errors by default.
4. Treat new or modified rules as proposals unless the user authorizes persistence.
5. Validate with `python3 scripts/run_context_observation_compressor_selftest.py`.
