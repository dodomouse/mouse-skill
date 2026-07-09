# Wuyong Skill Cluster v1.0-rc1 Release Notes

Release candidate date: 2026-04-29

## Scope

`v1.0-rc1` freezes the current Wuyong Skill Cluster as an installable, self-testable, prompt-renderable, profile-aware, CI-covered local skill suite.

The release candidate includes 16 repo-managed `wuyong-*` skills, 16 prompt packs, synthetic profile examples, deterministic cluster/execution flow selftests, and one-command healthcheck coverage.

## Skills

Execution modes:

- `wuyong-habit-lite` `1.1`
- `wuyong-habit-full` `1.1`
- `wuyong-habit` `4.3`
- `wuyong-task-playdown` `5.4`

Cluster support skills:

- `wuyong-skill-auditor` `0.9`
- `wuyong-hmex-intake` `0.3`
- `wuyong-knowledge-router` `0.3`
- `wuyong-code-map` `0.3`
- `wuyong-testcase-normalizer` `0.3`
- `wuyong-interface-designer` `0.3`
- `wuyong-vertical-slice-planner` `0.3`
- `wuyong-evidence-guardian` `0.4`

Execution support skills:

- `wuyong-tdd-slice` `0.1`
- `wuyong-diagnose-loop` `0.1`
- `wuyong-operation-guardrails` `0.1`
- `wuyong-knowledge-distiller` `0.1`

## Prompt Packs

Prompt packs are rendered by `scripts/render_prompt_pack.py` and validated by `scripts/run_prompt_pack_selftest.py`.

Included packs:

- `healthcheck`
- `existing-context-readonly-audit`
- `cluster-flow-dry-run`
- `playdown-plan-only`
- `playdown-supervisor`
- `playdown-worker-one-shot`
- `evidence-review`
- `knowledge-update-review`
- `skill-audit`
- `tdd-slice`
- `diagnose-loop`
- `operation-guardrails`
- `knowledge-distill`
- `execution-flow-dry-run`

## Profiles

Synthetic profile examples live under `profiles/examples/`:

- `local-dry-run.example.json`

Real profiles should live outside this repository and must not contain secrets, real private paths, customer data, or restricted material committed to `aiskill`.

## Deterministic Selftests

Cluster flow:

- Entry: `python3 scripts/run_cluster_flow_selftest.py`
- Verifies support-skill document flow from HMEX intake through skill audit.

Execution flow:

- Entry: `python3 scripts/run_execution_flow_selftest.py`
- Verifies operation guardrails, TDD slice, diagnose loop, evidence review, knowledge distillation, and execution audit document flow.

Prompt packs:

- Entry: `python3 scripts/run_prompt_pack_selftest.py`
- Verifies required prompt packs, sections, variables, forbidden patterns, and rendering.

Profiles:

- Entry: `python3 scripts/run_profile_selftest.py`
- Verifies synthetic profile schema, profile rendering, and forbidden path/secret patterns.

All deterministic checks:

- Entry: `python3 scripts/run_all_checks.py --include-install`
- CI entry: `.github/workflows/ci.yml`

## Release Validation

Local validation for this release candidate must pass:

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py --include-all-checks
python3 scripts/run_all_checks.py --include-install
python3 scripts/run_execution_flow_selftest.py
python3 scripts/run_execution_flow_selftest.py --format json
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/run_profile_selftest.py
find . -path './wuyong-*/scripts/self-test.sh' -print -exec bash {} \;
```

Expected result:

- version registry: PASS
- cluster audit with all checks: PASS
- one-command healthcheck with temporary install: PASS
- execution flow selftest: PASS
- prompt pack selftest: PASS
- profile selftest: PASS
- all 16 skill self-tests: PASS

## Safety Notes

- No third-party skill source is vendored.
- Synthetic fixtures use synthetic paths only.
- Raw evidence remains outside Markdown-only context.
- CI uses deterministic local checks only and does not use secrets or publish changes.
