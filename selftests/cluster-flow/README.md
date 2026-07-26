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

Wizard 内建的 Bug/Test 规则不进入 synthetic flow 默认链；真实 Worker 阶段按风险使用这些规则，并仅在路由需要时加载保留的 `wuyong-operation-guardrails` 和 `wuyong-knowledge-distiller`。

For `v1.0-rc1`, this selftest is part of the release healthcheck through `scripts/run_all_checks.py`.
