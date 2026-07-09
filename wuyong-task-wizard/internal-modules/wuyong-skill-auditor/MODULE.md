---
name: wuyong-skill-auditor
description: 当用户需要审计本仓库自维护 skill、外部 upstream skill、cluster flow dry-run、synthetic execution flow、prompt pack/runbook、profile/path contract、root storage layout、canonical internal skill coverage、one-command healthcheck、CI 工作流、执行期 skill、bugfix discipline、unified public entry、orphan takeover 或 default closeout sync 覆盖，检查是否符合 CUSTOM_SKILL_SPEC.md、版本索引、no-vendor、触发描述、资源拆分和验证要求时使用。
---

# wuyong-skill-auditor

`wuyong-skill-auditor` 用于审计 skill 的结构、触发边界、证据和仓库治理风险。

## 优先入口

- 本地集群审计：`python3 scripts/audit_skill_cluster.py`
- Prompt pack 审计：`python3 scripts/run_prompt_pack_selftest.py`
- Profile 审计：`python3 scripts/run_profile_selftest.py`
- Task wizard 审计：`python3 scripts/run_task_wizard_selftest.py`
- Closeout sync 审计：`python3 scripts/run_closeout_sync_selftest.py`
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

- `wuyong-tdd-slice`
- `wuyong-diagnose-loop`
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

`run_execution_flow_selftest.py` 是 deterministic synthetic execution flow。它不调用 LLM、不联网、不访问真实项目，用于验证 operation guardrails、TDD slice、diagnose loop、evidence guardian、knowledge distiller 和 skill auditor 的执行期文档链路。

## v1.1 Interactive Task Wizard

v1.1 后，auditor 需要检查 task wizard：

- 是否有 question bank。
- 是否有 task classification。
- 是否有 routing matrix。
- 是否有 output template。
- 是否有 task-wizard prompt pack。
- 是否有 task wizard selftest。

完整审计顺序补充：

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/render_prompt_pack.py --name task-wizard
```

`run_task_wizard_selftest.py` 是 deterministic synthetic wizard selftest。它验证空白激活主菜单、bugfix 菜单、healthcheck 菜单、large/playdown plan-only、路径与资料边界编号选项，以及不要求用户选择内部 skill 名称。

## v1.2 Conversation-First Task Wizard

auditor 需要增加 task wizard conversation-first 审计覆盖，检查：

- 空白激活。
- 首轮问题。
- 缺失信息。
- 任务分级。
- 不直接执行。
- 不要求用户自己渲染 prompt。
- 不输出长篇说明文档。

必跑命令：

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_task_wizard_selftest.py --format json
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
```

## v1.3 Bugfix Discipline

auditor 需要增加 bugfix discipline 审计覆盖，检查：

- bug 修复纪律。
- surgical diff。
- reproduction。
- success criteria。
- prompt pack。
- selftest。

必跑命令：

```bash
python3 scripts/run_bugfix_discipline_selftest.py
python3 scripts/run_bugfix_discipline_selftest.py --format json
python3 scripts/audit_skill_cluster.py --include-bugfix-discipline-selftest
python3 scripts/render_prompt_pack.py --name bugfix-discipline
```

## v1.4 Unified Public Entry

auditor 需要增加 unified public entry 审计覆盖，检查：

- task wizard 6 项主菜单。
- 中文编号选项。
- bugfix 合并到 task wizard。
- healthcheck 合并到 task wizard。
- 不要求用户选择内部 skill 名称。
- 不输出复制 prompt。
- 当前对话内继续执行。

必跑命令：

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_task_wizard_selftest.py --format json
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/render_prompt_pack.py --name task-wizard
```

## v1.5 Orphan Codex Takeover

auditor 需要增加 orphan takeover 审计覆盖，检查：

- wizard 第 5 菜单。
- takeover protocol。
- takeover report template。
- no-context selftest。
- takeover 默认只读，不自动 commit、push、删除、reset、clean 或回滚文件。

必跑命令：

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_task_wizard_selftest.py --format json
python3 scripts/audit_skill_cluster.py --include-task-wizard-selftest
python3 scripts/render_prompt_pack.py --name task-wizard
```

## Default Closeout Sync

auditor 需要增加 default closeout sync 审计覆盖，检查：

- closeout hook。
- `wuyong-closeout-sync`。
- task wizard 默认收尾。
- closeout-sync prompt pack。
- closeout sync selftest。
- no extra public menu。

必跑命令：

```bash
python3 scripts/run_closeout_sync_selftest.py
python3 scripts/run_closeout_sync_selftest.py --format json
python3 scripts/audit_skill_cluster.py --include-closeout-sync-selftest
python3 scripts/render_prompt_pack.py --name closeout-sync --profile profiles/examples/local-dry-run.example.json --var COMPLETED_WORK="Synthetic feature completed" --var CHANGED_FILES="README.md, src/example.py" --var EVIDENCE_MANIFEST="/tmp/wuyong-synthetic/context/evidence-manifest.md" --var SYNC_SCOPE="read-only proposal"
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
python3 scripts/run_bugfix_discipline_selftest.py
python3 scripts/run_closeout_sync_selftest.py
python3 scripts/wuyong_skill_versions.py verify
```

最终交付必须包含审计范围、证据路径、失败项、未验证项和下一步。
