---
name: wuyong-skill-auditor
description: 内部审计本仓库 skill、upstream adoption、Registry、routing、prompt pack、CI 和强模型 Wizard 合同，检查 no-menu、Direct/Managed、风险验证、no-vendor 与派生 metadata 一致性。
---

# wuyong-skill-auditor

`wuyong-skill-auditor` 用于审计 skill 的结构、触发边界、证据和仓库治理风险。

## 优先入口

- 本地集群审计：`python3 scripts/audit_skill_cluster.py`
- Prompt pack 审计：`python3 scripts/run_prompt_pack_selftest.py`
- Profile 审计：`python3 scripts/run_profile_selftest.py`
- Task wizard 审计：`python3 scripts/run_task_wizard_selftest.py`
- Wizard 路由审计：`python3 scripts/run_routing_consistency_selftest.py`
- 一键健康检查：`python3 scripts/run_all_checks.py`
- 版本一致性审计：`python3 scripts/wuyong_skill_versions.py verify`
- 仓库规范：`CUSTOM_SKILL_SPEC.md`
- 版本索引：`wuyong-skill-versions.md`
- Trigger eval 参考：`references/trigger-eval.md`
- 外部审计输出：`upstream-audits/`
- 集群说明：`WUYONG_SKILL_CLUSTER.md`

## 核心约束

- 不复制第三方 skill 源码。
- 不新增非 `wuyong-*` 的本地 skill 源码目录。
- 审计结论必须区分 pass、partial、blocked、unverified。
- 外部 skill 只能记录来源、安装方式、可借鉴模式、风险和本地采用建议。
- 吸收外部 skill 的优秀模式时，只能转化为本地规则、模板、测试或审计项；不得复制第三方源码、包元数据或安装脚本。
- 新增或修改 skill description 时，应设计 trigger / non-trigger 用例，检查误触发、漏触发和 canonical 路由冲突。
- 本地 skill 必须检查 `SKILL.md`、`VERSION` 和 `wuyong-skill-versions.md` 登记。

## 标准流程

1. 读取 `README.md`、`CUSTOM_SKILL_SPEC.md` 和 `wuyong-skill-versions.md`。
2. 确认审计对象是本地 skill 还是外部 upstream。
3. 对本地 skill 检查目录名、frontmatter、版本、资源拆分和验证入口。
4. 对外部 upstream 只记录链接和审计摘要，不复制源码。
5. 对触发描述、路由矩阵、prompt pack 和自测覆盖执行 trigger eval 审计。
6. 输出审计表：问题、严重度、证据、建议动作、状态。

## v0.3 本地集群审计

本地集群审计优先运行：

```bash
python3 scripts/audit_skill_cluster.py
```

版本一致性审计继续运行：

```bash
python3 scripts/wuyong_skill_versions.py verify
```

单 skill 自检：

```bash
bash <skill>/scripts/self-test.sh
```

## Trigger Eval 审计

本地 skill 新增或修改 description、公开入口、routing matrix 或 prompt pack 后，应读取 `references/trigger-eval.md` 并检查：

- 至少 3 个应触发用例。
- 至少 3 个不应触发用例。
- 与 `wuyong-task-wizard`、legacy alias 和内部 canonical skill names 不冲突。
- 不要求用户选择内部 skill 名称。
- 自测或 prompt pack 覆盖关键触发边界。

## v0.4 Cluster Flow Dry-Run

完整集群审计推荐顺序：

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest
find . -path './wuyong-*/scripts/self-test.sh' -print -exec bash {} \;
```

`run_cluster_flow_selftest.py` 是 deterministic synthetic dry-run。它不调用 LLM、不联网、不访问真实项目，用于验证 HMEX intake、code map、testcase normalizer、interface designer、vertical slice planner、evidence guardian、knowledge router 和 skill auditor 的标准文档链路。

## v0.5 Prompt Pack & Runbook

Prompt pack / runbook 审计推荐顺序：

```bash
python3 scripts/render_prompt_pack.py --list
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
```

`render_prompt_pack.py` 用于把 `prompt-packs/` 中的标准启动 prompt 渲染为完整提示词。`run_prompt_pack_selftest.py` 用于检查 prompt pack 索引、必填章节、变量占位符、禁止模式和 dummy rendering。

## v0.6 Profile & Path Contract

完整审计顺序：

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/run_profile_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest --include-profile-selftest
find . -path './wuyong-*/scripts/self-test.sh' -print -exec bash {} \;
```

`validate_profile.py` 校验 local profile 的 path contract、root 映射、默认 commit/push 策略和 secret-like 字符串。`render_prompt_pack.py --profile` 用 profile 的 `prompt_variables` 渲染 prompt pack，并允许 `--var KEY=VALUE` 覆盖单个变量。

## v0.7 CI & One-Command Healthcheck

完整审计顺序：

```bash
python3 scripts/run_all_checks.py
python3 scripts/run_all_checks.py --include-install
python3 scripts/audit_skill_cluster.py --include-all-checks
```

`run_all_checks.py` 是本地一键健康检查入口。GitHub Actions 使用 `.github/workflows/ci.yml` 在 push、pull_request 和 workflow_dispatch 时运行 deterministic 检查，不使用 secrets、不提交、不推送。

## v0.8 Execution Skill Expansion

v0.8 后，auditor 需要确认执行期 skill 具备：

- install scripts
- self-tests
- templates
- no-vendor
- dangerous command guardrail context
- prompt pack coverage

执行期 skill 范围：

- `wuyong-operation-guardrails`
- `wuyong-knowledge-distiller`

审计时必须确认这些 skill 已登记到 `wuyong-skill-versions.md`，有 `references/README.md`、`templates/README.md` 和至少一个输出模板，并能被 `python3 scripts/run_all_checks.py` 覆盖。

## v0.9 Synthetic Execution Flow Selftest

完整审计顺序补充：

```bash
python3 scripts/run_execution_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
python3 scripts/run_all_checks.py
```

`run_execution_flow_selftest.py` 是 deterministic synthetic execution flow。它不调用 LLM、不联网、不访问真实项目，用于验证保留的执行支持、evidence guardian、knowledge distiller 和 skill auditor 文档链路；Bug/Test/Verification 规则由 `wuyong-task-wizard` 内建。

## 当前强模型 Wizard 合同

auditor 必须把以下内容视为活跃合同：

- 唯一公开入口是 `wuyong-task-wizard`，用户直接描述任务；入口使用 no-menu Instruction Analysis，不要求 route id 或内部 module 名。
- 普通任务使用 `Direct Execution`：调查、修改、验证、报告；默认不输出计划、不创建任务号或 runtime artifact、不进入 workflow、不启动 reviewer、不创建 worktree，也不增加用户确认。
- `Managed Workflow` 只在显式 workflow/bounded loop、跨会话恢复、多个真实独立 Work Unit、持久化 evidence 或有界恢复时准入。
- Bug、Test 和 Review 是 Wizard 的短规则，不恢复独立 cognitive discipline module。
- 测试发现复用项目原生结构；review 按风险触发；`Verification Gate` 仍是唯一完成权限。
- Closeout Sync 仅由 managed-workflow、resume、publish 或 explicit-knowledge-sync 路径按需加载；Direct Execution 不加载。
- 旧名称只允许 legacy normalization，不得恢复旧执行链、固定菜单或外部 provider。

必跑命令：

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/run_internal_module_route_scope_selftest.py
python3 scripts/run_strong_model_wizard_residual_selftest.py
```

## Root Storage Layout

auditor 需要增加 root storage layout 审计覆盖，检查：

- CONTEXT_ROOT existing governance。
- ARTIFACT_ROOT initialization。
- KNOWLEDGE_ROOT README / AGENTS 优先。
- migration proposal。
- path contract。

必跑命令：

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_task_wizard_selftest.py --format json
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/render_prompt_pack.py --name task-wizard
```

## Canonical Internal Skill Coverage

auditor 需要增加 canonical internal skill coverage 审计，检查：

- `wuyong-task-wizard/references/internal-skill-coverage.md`。
- wizard routing matrix 中完整 canonical skill names。
- canonical execution modes 使用 `wuyong-habit-lite` / `wuyong-habit-full`。
- healthcheck 关联 `wuyong-skill-auditor`、`scripts/audit_skill_cluster.py` 和 `scripts/run_all_checks.py`。
- 不新增公开入口或额外默认菜单项。

## V4.3 Capability Metadata & Routing Observability

auditor 需要增加 capability metadata 审计覆盖，检查：

- 每个 registry 登记 skill 都有 `skill.capability.json`。
- capability registry freshness。
- trigger / non-trigger eval 覆盖。
- routing matrix 与 capability metadata 一致。
- risk / resource scope 明确。
- docs / registry skill-count drift。

必跑命令：

```bash
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/audit_skill_cluster.py --include-v1-8
```

必跑命令：

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_task_wizard_selftest.py --format json
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/render_prompt_pack.py --name task-wizard
```

## 交付与验证

本地审计至少运行：

```bash
python3 scripts/run_all_checks.py
python3 scripts/audit_skill_cluster.py
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/run_profile_selftest.py
python3 scripts/run_execution_flow_selftest.py
python3 scripts/run_task_wizard_selftest.py
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/wuyong_skill_versions.py verify
```

最终交付必须包含审计范围、证据路径、失败项、未验证项和下一步。
