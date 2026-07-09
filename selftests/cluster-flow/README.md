# Cluster Flow Dry-Run Selftest

This directory contains a deterministic synthetic fixture for Wuyong Skill Cluster flow validation.

It does not access real projects, does not modify `CONTEXT_ROOT`, and does not create raw evidence. The fixture is only used by:

```bash
python3 scripts/run_cluster_flow_selftest.py
```

The selftest simulates this support-skill chain:

```text
hmex-intake
-> code-map
-> testcase-normalizer
-> interface-designer
-> vertical-slice-planner
-> evidence-guardian
-> knowledge-router
-> skill-auditor
```

Generated output goes to a temporary directory unless `--keep-output` is provided.

v0.8 execution skills do not enter the synthetic flow default chain. Real Worker stages can later attach `wuyong-tdd-slice`, `wuyong-diagnose-loop`, `wuyong-operation-guardrails`, and `wuyong-knowledge-distiller` after planning.

For `v1.0-rc1`, this selftest is part of the release healthcheck through `scripts/run_all_checks.py`.
