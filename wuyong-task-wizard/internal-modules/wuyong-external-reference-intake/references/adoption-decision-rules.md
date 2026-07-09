# Adoption Decision Rules

Adoption Matrix 的目标是判断外部思想是否应该进入本仓，以及进入哪一层。

## 决策值

| decision | 使用条件 |
| --- | --- |
| already-covered | 现有 `wuyong-*` skill、reference、template 或 gate 已覆盖 |
| extend-existing-skill | 需要增强现有 internal skill，不需要新增公开入口 |
| create-new-wuyong-skill | 有稳定高频流程、边界清晰、可验证，且现有 skill 不覆盖 |
| add-template-only | 只是输出格式、表格或报告骨架 |
| add-reference-only | 只是规则说明、注意事项或 no-vendor audit |
| external-install-only | 用户明确要安装外部工具时另走安装授权；本仓只记录来源 |
| reject | 违反 no-vendor、安全、版权、scope 或本地原则 |
| defer | 信息不足、风险未清、需人工确认或验证成本过高 |

## 映射顺序

1. 先查现有 `wuyong-*` skill 和 `CUSTOM_SKILL_SPEC.md`。
2. 能扩展现有 skill 时，不新增 skill。
3. 能用 template / reference 落地时，不新增脚本。
4. 需要脚本时，必须无外部依赖、无网络默认、可自检。
5. 不把外部项目目录结构、第三方模板或 upstream `SKILL.md` 改名复制成本地 skill。

## Required Tests

- 修改版本或 capability metadata：运行 `python3 scripts/wuyong_skill_versions.py verify`、`python3 scripts/validate_skill_capabilities.py`、`python3 scripts/build_skill_capability_registry.py --check`。
- 修改 routing：运行 `python3 scripts/run_routing_consistency_selftest.py`。
- 修改 trigger：运行 `python3 scripts/run_trigger_eval_selftest.py`。
- 新增 skill：运行该 skill 的 `scripts/self-test.sh`。

## Knowledge Routing

- `ARTIFACT_ROOT`：raw PDF text、截图、原始网页、raw logs、trace、JSON dump。
- `CONTEXT_ROOT`：Source Card、Claim Map、Adoption Matrix、summary、manifest、links。
- `KNOWLEDGE_ROOT`：只接受 proposal-first；verified promotion 需要治理和用户确认。
