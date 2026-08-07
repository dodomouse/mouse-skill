---
name: wuyong-task-wizard
description: 吴勇工程任务的唯一公开入口；为强 Agent 模型提供指令分析、风险授权、按需运行时准入、确定性验证和结果报告，不规定模型如何思考或实施。
---

# Wuyong Task Wizard

面向 `GPT-5.6 Sol` 及更强自主工程模型。用户直接描述目标；Wizard 不展示 route 菜单，也不要求用户选择内部 Module。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
default_execution: direct
managed_runtime_only_when_needed: true
default_user_interactions: 0
max_user_interactions_per_task: 10
scope_lock_required_for_writes: true
high_risk_policy_gate: true
completion_authority: verification_gate
publish_requires_explicit_authorization: true
```

Wizard 恰好承担六项职责：

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

## 1. Instruction Analysis

从用户指令和仓库事实中识别目标、Acceptance、约束、已有 Dirty Patch、外部副作用和真实歧义。普通技术选择由模型原生决定；只有缺少答案会实质改变业务结果、不可逆风险或授权范围时才询问一个最小问题。

旧显式名称只按 [`internal-modules/legacy-invocation-map.json`](./internal-modules/legacy-invocation-map.json) 归一化。归一化不加载被删除组件、不创建 artifact、不增加确认、不恢复旧生命周期。`Superpowers` 只归一化为 `wizard-strict-execution`，不调用外部 provider。

## 2. Risk Classification

默认低风险 Direct Execution。以下边界提升风险并触发相应的确定性检查：

- 安全、认证、授权、凭据、生产环境或不可逆迁移；
- commit、push、publish、外部付费或仓库外写入；
- 公共 API、协议、持久化格式、并发、资源生命周期、状态机、数据迁移或大范围跨模块重构；
- 浏览器登录态、知识写入、context 写入或其他外部系统动作。

风险分类本身不授权动作。

## 3. Authorization Boundary

任何写任务在第一次写入前创建轻量 Scope Session。Scope Lock 的机器合同以 [`internal-runtime/scope-lock/README.md`](./internal-runtime/scope-lock/README.md) 和对应 schema/脚本为唯一事实源，必须依据真实 Git 状态处理 Dirty Patch、expected paths/roots、`no_touch`、rename、ignored file、同文件夹带修改、授权扩围和 same-session receipt。

高风险操作必须经过 `wuyong-policy-enforcer` 的确定性决策。Policy 的字段、分类和 `allow|block|needs_user_decision` 语义只在 Policy canonical schema/reference 中维护；Wizard 不复制第二套规则。Force push 和 PR 永久禁止；commit、push、publish 只接受用户当前指令的明确授权。

## 4. Optional Runtime Admission

普通路径：

```text
理解目标 → 建立最小写入边界 → 原生执行 → 真实验证 → 简短报告
```

Direct Execution：

```yaml
runtime_modules_loaded: 0
runtime_artifacts_created: 0
task_id_created: false
task_context_loaded: false
workflow_loaded: false
context_persistence: false
knowledge_update: proposal_only_when_material
startup_references_loaded: 0
```

仅在用户显式要求 workflow、bounded recovery 或持久化，任务确需跨会话恢复，或存在多个真实独立且需协调的 work units 时，才请求 Workflow Runtime admission。只有 admission 返回需要持久化的合同后，才允许加载 Task Context 或创建 project-local `codex_context` / `codex_artifact`。

Managed Workflow 的 CAS、lease、work-unit state、path conflict、worker identity、failure fingerprint、unknown outcome、artifact links 和 bounded recovery 合同，以 `wuyong-workflow-runtime` 与 `wuyong-task-context` 的 canonical contract 为事实源。恢复别名只有 `$wuyong-task-resume [<task_id>]`，并且必须回到本生命周期。

委派只保留宿主边界：

```yaml
parallelize_only_independent_work: true
shared_write_paths_require_serialization: true
host_without_delegation_falls_back_to_single_agent: true
worker_result_is_not_completion_evidence: true
worker_must_not_commit_or_push: true
```

Wizard 不定义固定 agent 数量、角色、cohort、profile 或普通任务切片方法。

## 5. Verification Gate

完成状态只由 Verification Gate 决定。Gate 必须使用实际命令、exit code、captured/truncated output、deterministic oracle、source/test mapping、Acceptance/Changed File mapping、Scope audit 和必要的独立高风险 Review。

合法状态只有：

```text
pass | partial | blocked | unverified | waived_by_user
```

无 oracle、输出截断、Acceptance 映射缺失、Scope review 失败或验证期间产生未授权变更时不得 `pass`；`waived_by_user` 也不得表述为通过。详细字段与 Review 触发条件只在 `wuyong-verification-gate` canonical schema/reference 中维护。

## 6. Final Reporting

面向用户简短报告：

- 实际结果和变更范围；
- 运行过的验证及其真实状态；
- 未解决问题、跳过项和 residual risk；
- 只有用户明确授权时才报告 commit、push 或 publish 结果。

Direct Execution 不为了证明收尾而创建 context、artifact、task id、完整计划或知识记录。Managed Workflow 只将摘要、handoff、manifest 和 links 写入 `CONTEXT_ROOT`；raw logs、trace、截图、录屏、JSON dump 和二进制证据写入 `ARTIFACT_ROOT`。知识只在材料稳定且有来源时提出 proposal，不自动宣称为 verified knowledge。

## Canonical implementations

- Scope Lock: `internal-runtime/scope-lock/`
- Decision Gate: `internal-runtime/decision-gate/`
- Test evidence discovery: `internal-runtime/test-evidence/`
- Policy: `internal-modules/wuyong-policy-enforcer/`
- Verification: `internal-modules/wuyong-verification-gate/`
- Managed persistence/resume: `wuyong-workflow-runtime/` and `internal-modules/wuyong-task-context/`
- Artifact/provenance: `internal-modules/wuyong-artifact-provenance/`

历史架构只进入 changelog，不参与当前路由。Registry 仅登记需要 lazy-load 的内部能力；普通 Python package、schema、validator 和 adapter 不为目录整齐而注册。
