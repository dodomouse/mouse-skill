# Upstream Audit: 25个Skills详解：从生产力清单到AI工作流资产

## Source Metadata

- source title: 25个Skills详解：从生产力清单到AI工作流资产
- source type: WeChat exported PDF / article
- access status: provided-by-user-pdf
- source location: /Users/wuyong/Downloads/25个Skills详解：从生产力清单到AI工作流资产.pdf
- summary basis: user-provided core claims only
- full text copied: no
- copyright policy: summary only, no full text copied

## Core Claims

- Skill should behave like a small runbook, not only a prompt collection.
- A good skill should state triggers, input boundaries, execution steps, resource dependencies, output shape, stop criteria and acceptance method.
- Team-level skill libraries need governance: owner, version, scope, tools, never, review, retire and operating metrics.
- Skill adoption should start from high-frequency, low-risk and reviewable workflows, not from installing every template at once.

## Adoption Points

- Add `wuyong-external-reference-intake` to turn outside ideas into Source Card, Claim Map and Adoption Matrix before any local change.
- Add governance template fields for owner/version/scope/tools/never/review/retire/usage metrics.
- Extend `CUSTOM_SKILL_SPEC.md` with external reference adoption and governance rules.
- Keep public entry unchanged: `wuyong-task-wizard` remains the only public task entry.

## Rejected Points

- Do not copy the article full text.
- Do not copy any external 25-skill template body.
- Do not create a seventh task-wizard menu item.
- Do not require users to remember new internal skill names.
- Do not install or vendor third-party tools because an article recommends them.

## Target Aiskill Changes

- `wuyong-external-reference-intake/`
- `templates/skill-governance/template.md`
- `CUSTOM_SKILL_SPEC.md`
- `WUYONG_SKILL_CLUSTER.md`
- `wuyong-task-wizard/references/routing-matrix.md`

## No-Vendor Decision

No-vendor decision: only source metadata, compressed summary, claim map, adoption/rejection notes and local rewrite proposals are stored. No article full text, third-party source, external templates, installers, wrappers or binary assets are copied into this repository.

## Follow-up Tests

- `python3 scripts/wuyong_skill_versions.py verify`
- `python3 scripts/validate_skill_capabilities.py`
- `python3 scripts/build_skill_capability_registry.py --check`
- `python3 scripts/run_trigger_eval_selftest.py`
- `python3 scripts/run_routing_consistency_selftest.py`
- `bash wuyong-external-reference-intake/scripts/self-test.sh`
