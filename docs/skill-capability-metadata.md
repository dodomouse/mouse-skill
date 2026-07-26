# Skill Capability Metadata

`skill.capability.json` 是 V4.3 新增的机器可读能力 metadata。它让 registry builder、auditor、trigger eval、routing consistency selftest 和 wizard 的 Routing Decision Record 可以读取稳定字段，而不是让 wizard 在运行时从长篇 Markdown 中猜测或生成能力边界。

V9.0 的 Wizard 强模型基线为：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

这些字段描述目标模型级别，不是新的运行时审批门。弱模型只能 best-effort 执行，不能因此恢复固定菜单、认知型 helper 或无 Evidence 完成声明。

## 与现有文件的关系

- `SKILL.md`：给人和模型读，描述触发场景、约束、流程和交付。
- `VERSION`：保存单个 skill 的版本号。
- `wuyong-skill-versions.md`：仍然是 repo-managed skill 名称、路径和版本的 source of truth。
- `skill.capability.json`：补充机器可读能力、路由、风险和验证 metadata。
- `registry/wuyong-skill-capabilities.json`：由脚本生成的派生索引，不是新的版本 source of truth。
- `metadata_sync`：记录哪些字段由开发 / 发布阶段同步脚本维护，以及当前源文件 hash。

如果这些文件冲突，版本和路径以 `wuyong-skill-versions.md` 为准，然后修正 `VERSION`、`SKILL.md` frontmatter 和 capability metadata。

## 字段说明

- `schema_version`：当前生成版本为 `1.1`；兼容读取 legacy `1.0`。
- `skill`：名称、版本、路径、角色、`public_entry`、`discoverable`，以及 source-of-truth 文件。
- `scheduling`：触发意图、适用/不适用场景、内部 route template、激活优先级、habit mode 要求，以及兼容/冲突 skill。
- `routing`：公开入口状态、内部 wizard route、canonical internal name、`public_modifier`、direct activation 语义、prompt packs、references、templates 和 selftests。
- `risk`：风险等级、读写资源、是否运行命令、是否使用 git、是否可能 commit/push、是否可能访问网络或 credentials、授权边界和 raw evidence 策略。
- `validation`：必需文件、必需 marker、验证命令、覆盖来源和 trigger eval cases。
- `notes`：人类摘要、manual review 状态和未知项。
- `metadata_sync`：同步模式、源文件 hash、人工字段、生成字段、同步时间和同步工具。

## Role 分类

- `public-entry`：唯一公开入口，目前只能是 `wuyong-task-wizard`。
- `execution-mode`：habit 或 playdown 执行模式。
- `task-intake`：需求、源码、用例、接口或切片规划。
- `execution-support`：bugfix、diagnose、TDD、operation guardrails 等执行期能力。
- `evidence-knowledge`：证据、知识路由、知识提炼、closeout。
- `audit`：集群审计。
- `internal-support`：内部支撑能力。

## Risk Summary

`risk` 必须说明可读、可写、命令、git、commit/push、credentials 和授权边界。高风险 skill 不能隐藏能力：

- `wuyong-habit-full` 必须明确 Worker 不 commit、不 push；发布只接受用户原始指令的对应授权。
- `wuyong-task-playdown` 只有通过 Optional Runtime Admission 才物化 work unit；合同内普通执行不逐 slice 重复确认。
- `wuyong-operation-guardrails` 不直接执行危险命令，只输出 allow / block / needs_user_decision。
- `wuyong-evidence-guardian` 的 raw evidence 只能进入 artifact root，不进 Markdown-only context。
- `wuyong-knowledge-router`、`wuyong-knowledge-distiller` 和 `wuyong-closeout-sync` 默认 proposal-only。

## Wizard 与 Test Evidence

Wizard 只承担六项职责：`Instruction Analysis`、`Risk Classification`、`Authorization Boundary`、`Optional Runtime Admission`、`Verification Gate` 和 `Final Reporting`。技术分析、内部计划、实现、调试、测试和普通自审由原生强模型完成，不注册为新的 skill/module。

Direct Execution 默认零可见/持久化计划、零例行确认、零 runtime artifact。只有通过 Optional Runtime Admission 后，runtime tools 才物化和调度独立 work unit；无真实 subagent 能力时默认回退单 Agent 连续执行。

Test Evidence 位于 `wuyong-task-wizard/internal-runtime/test-evidence/`。它发现项目原生测试结构、runner 和配置，记录 Source/Test Mapping、命令、完整退出码、Evidence 与 waiver；不作为 discoverable skill/module，不规定统一测试目录，也不定义测试方法论。

## 新增一个 Skill

1. 新建 `wuyong-*` 目录，包含 `SKILL.md`、`VERSION` 和 `skill.capability.json`。
2. 在 `wuyong-skill-versions.md` fenced JSON 中登记名称、版本和路径。
3. 根据真实 references、templates、scripts、prompt packs 和 selftests 填 capability metadata。
4. 不确定的能力使用空数组、`false`、`unknown` 或 `manual_review_required: true`。
5. 不要把第三方互联网 skill 源码 vendor 进仓库。

## 更新一个 Skill

1. 修改 `SKILL.md` 或资源文件后，先运行 `python3 scripts/sync_skill_capabilities.py --check` 查看确定性字段是否漂移。
2. 用 `python3 scripts/sync_skill_capabilities.py --write` 同步确定性字段和 source hashes。
3. 人工复核 `scheduling`、`risk`、`notes` 和 `validation.trigger_eval_cases`；这些字段不会被 sync 脚本盲目覆盖。
4. 如果版本变更，同步 `<skill>/VERSION` 和 `wuyong-skill-versions.md`。
5. 如果 prompt pack、selftest 或 routing matrix 引用变化，运行 drift 检查。

## 校验命令

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/validate_skill_capabilities.py --schema
python3 scripts/validate_skill_capabilities.py --sync
python3 scripts/validate_skill_capabilities.py --schema --sync
python3 scripts/sync_skill_capabilities.py --check
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/audit_skill_cluster.py --include-v1-8
python3 scripts/run_all_checks.py
```

生成派生 registry：

```bash
python3 scripts/build_skill_capability_registry.py
```

## Drift 处理

常见 drift：

- registry 登记 skill 但缺少 `skill.capability.json`。
- capability 的 name/path/version 与 registry 或 `VERSION` 不一致。
- 多个 skill 标记为 `public_entry`。
- routing matrix 引用了不存在的 canonical skill。
- internal-skill-coverage 漏掉 registry 内部 skill。
- prompt pack 或 selftest 引用已不存在的 skill 名称。
- README 或 cluster 文档写死的当前 skill 数量与 registry 不一致。

处理方式是修正源文件，然后重新生成 `registry/wuyong-skill-capabilities.json`，再运行 `--check`。

确定性同步命令：

```bash
python3 scripts/sync_skill_capabilities.py --write
python3 scripts/validate_skill_capabilities.py --schema --sync
python3 scripts/build_skill_capability_registry.py
python3 scripts/build_skill_capability_registry.py --check
```

## Routing Decision Record

`wuyong-task-wizard` 不显示固定公开菜单。Routing Decision Record 是内部解释章节，用于说明：

- 选择了哪个内部 route template。
- 匹配了什么 intent。
- 任务如何分类。
- 是否需要 Optional Runtime Admission。
- 是否使用 capability metadata。
- registry 状态是 pass、stale、missing 还是 invalid。
- 匹配了哪些 capability 字段。
- risk summary 和 authorization boundary。
- 如果 fallback，原因是什么。

Capability registry 缺失、过期或校验失败时，wizard 不应中断任务，而是 fallback 到 `references/routing-matrix.md`、`SKILL.md` 和 `prompt-packs/task-wizard.md`，并写明 `fallback_reason` 与 `suggested_fix_commands`。

Wizard 不在运行时实时生成或修改 `skill.capability.json`。同步动作只发生在开发 / 发布阶段。

## Direct Activation

`public_entry=true` 仍然只能属于 `wuyong-task-wizard`。显式调用不会创建第二个任务生命周期，而是归一化到唯一 wizard route/profile。

以下五个字段语义正交，不能由其中一个字段推导另一个字段：

- `public_entry` 表示唯一任务生命周期入口。
- `skill.discoverable` 表示可以被模型发现或被用户显式点名。
- `routing.public_modifier` 表示显式调用会修改 wizard route/profile，而不会创建第二个生命周期。
- `routing.direct_activation.allowed` 表示语法可被接受。
- `routing.direct_activation.normalization_target` 表示接受后必须归一化到的唯一 wizard route/profile。

兼容期内，legacy `schema_version=1.0` capability 可以缺省 `discoverable`、`public_modifier`、`normalization_target` 三个新增字段；`schema_version=1.1` 或显式提供任一新字段时，validator 执行完整关系校验。

默认内部 skill 必须使用：

```json
{
  "allowed": false,
  "syntax": [],
  "reason": "not directly activated; routed by wuyong-task-wizard"
}
```

当前 discoverable contract 与归一化目标为：

- `wuyong-task-wizard`：`public_modifier=false`，归一化到 `task-wizard`。
- `wuyong-code-map`：`public_modifier=false`，归一化到 `task-wizard+route_modifier=code-map`。
- `wuyong-business-map`：`public_modifier=false`，归一化到 `task-wizard+route_modifier=business-map`。
- `wuyong-check-version`：`public_modifier=false`，归一化到 `task-wizard+route_modifier=check-version`。
- `wuyong-workflow-runtime`：`public_modifier=true`，归一化到 `task-wizard+route_modifier=workflow-runtime`。
- `wuyong-loop-task`：`public_modifier=true`，归一化到 `task-wizard+route_modifier=bounded-loop`。
- `wuyong-habit-ultra`：`public_modifier=true`，归一化到 `task-wizard+habit_profile=ultra`。

## Trigger Eval

每个 repo-managed skill 至少提供 1 个 `should_trigger` 和 1 个 `should_not_trigger`。`wuyong-task-wizard` 和 `wuyong-skill-auditor` 至少各 3 个。Trigger eval 不调用 LLM，只检查覆盖、公开入口边界和内部 skill 暴露风险。

## 不 vendor 第三方源码

本仓库只保存 repo-managed `wuyong-*` skill 源码。互联网第三方 skill 只能记录来源、安装方式、审计摘要和可借鉴模式，不复制源码、包元数据或安装脚本。
