# Upstream Audit: Claude Code Skills 实践：为什么验证比生成更值得写进流程？

## Source Metadata

- source title: Claude Code Skills 实践：为什么验证比生成更值得写进流程？
- source type: WeChat exported PDF / article
- access status: provided-by-user-pdf
- source location: /Users/wuyong/Downloads/Claude Code Skills 实践：为什么验证比生成更值得写进流程？.pdf
- summary basis: user-provided core claims only
- full text copied: no
- copyright policy: summary only, no full text copied

## Core Claims

- Reliable agent output depends on model capability, context quality and a verification loop.
- Verification skills often have the highest impact on output quality.
- A skill is a directory with lazy-loaded references/scripts/templates/logs, not only a single Markdown file.
- Gotchas are lightweight regression memory for old team pitfalls.
- Skill descriptions are routing signals and should include use cases, preconditions and negative boundaries.
- Careful / freeze hooks should become policy and operation guardrails in this repository.
- Usage metrics and run ledgers help decide whether a skill is effective.

## Adoption Points

- Extend `wuyong-verification-orchestrator` with verification profiles, verification report and evidence matrix templates.
- Extend `wuyong-correction-memory` with gotchas ledger and gotcha entry template.
- Extend `wuyong-policy-enforcer` and `wuyong-operation-guardrails` with careful/freeze mode policy.
- Extend `wuyong-runtime-trace` with a compact skill usage ledger template.
- Keep lazy-loaded references/templates/scripts and avoid loading every skill at startup.

## Rejected Points

- Do not copy article text, screenshots, prompts or example templates.
- Do not install hooks, slash commands or global tools from the article.
- Do not write unverified article ideas into `KNOWLEDGE_ROOT`.
- Do not add a public menu item for verification, gotchas, careful/freeze or usage ledger.

## Target Aiskill Changes

- `wuyong-verification-orchestrator/references/verification-profiles.md`
- `wuyong-verification-orchestrator/templates/verification-report-template.md`
- `wuyong-verification-orchestrator/templates/evidence-matrix-template.md`
- `wuyong-correction-memory/references/gotchas-ledger.md`
- `wuyong-correction-memory/templates/gotcha-entry-template.md`
- `wuyong-policy-enforcer/references/careful-freeze-modes.md`
- `wuyong-operation-guardrails/references/careful-freeze-checks.md`
- `wuyong-runtime-trace/templates/skill-usage-ledger-template.md`

## No-Vendor Decision

No-vendor decision: only source metadata, compressed summary, claim map, adoption/rejection notes and local rewrite proposals are stored. No article full text, third-party source, external templates, installers, wrappers or binary assets are copied into this repository.

## Follow-up Tests

- `python3 scripts/wuyong_skill_versions.py verify`
- `python3 scripts/validate_skill_capabilities.py`
- `python3 scripts/build_skill_capability_registry.py --check`
- `python3 scripts/run_trigger_eval_selftest.py`
- `python3 scripts/run_routing_consistency_selftest.py`
- `python3 scripts/run_all_checks.py --mode quick --format json`
