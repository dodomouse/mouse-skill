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

从用户指令和仓库事实中确定 Acceptance、授权边界和真实业务歧义。当前任务已授权完成目标所需的仓库内读写、测试、构建、格式化、codegen 和本任务进程生命周期；只有答案会改变业务结果，或涉及未请求的生产、支付、凭据、不可逆外部动作时才询问一个最小问题。

旧显式名称只按 [`internal-modules/legacy-invocation-map.json`](./internal-modules/legacy-invocation-map.json) 归一化。归一化不加载被删除组件、不创建 artifact、不增加确认、不恢复旧生命周期。`Superpowers` 只归一化为 `wizard-strict-execution`，不调用外部 provider。

## 2. Risk Classification

默认低风险 Direct Execution。以下边界提升风险并触发相应的确定性检查：

- 安全、认证、授权、凭据、生产环境或不可逆迁移；
- commit、push、publish、外部付费或仓库外写入；
- 公共 API、协议、持久化格式、并发、资源生命周期、状态机、数据迁移或大范围跨模块重构；
- raw browser credential、仓库外 knowledge/context root 或其他真实外部系统风险。

风险分类为验证深度和真正的外部边界提供信号；普通本地可逆工程动作默认已由当前任务授权。

## 3. Authorization Boundary

写任务开始时创建 Scope Session，记录真实 Git baseline、任务前 Dirty File、baseline file states、expected hints 与 `no_touch`。`task_scope_kernel` 和用户 Acceptance 不可修改；执行中发现的验收项只能 append 到 `derived_acceptance`。当前工作树是 authoritative workspace，最终 actual Git diff 自动分类 requested change、required support、test/verification support、generated/tool output 和 unrelated change；`no_touch`、仓库越界和无可靠关联证据的额外修改阻断。

当写任务创建或更新 Scope Session、证明 required support、执行 final audit 或处理 closed Session 时，读取 [`references/scope-session.md`](./references/scope-session.md)；普通只读任务不加载它。

真正高风险操作经过 `wuyong-policy-enforcer` 的确定性决策。Policy 的字段、分类和 `allow|block|needs_user_decision` 语义只在 Policy canonical schema/reference 中维护；Wizard 不复制第二套规则。Force push 和 PR 永久禁止；commit、push、publish、新分支、生产、支付、凭据导出和不可逆外部动作要求用户当前指令明确要求，但明确要求后不得二次确认。

强限制：没有用户当前消息的显式创建新分支命令，绝对不允许创建新分支；提交、隔离、并发、Worktree、PR 或发布均不得推导授权。缺少 `branch-creation-authorized` 时直接 `block`，不得询问或建议；切换已有分支和只读查询除外。

## 4. Optional Runtime Admission

Direct Execution 是默认路径：

```yaml
runtime_modules_loaded: 0
runtime_artifacts_created: 0
task_id_created: false
task_context_loaded: false
workflow_loaded: false
context_persistence: false
development_knowledge_accumulation: incremental
code_map_update: automatic_incremental
business_map_promotion: automatic_when_material
external_business_research: conditional_only
startup_references_loaded: 0
```

Dev writes auto-sync touched Code Map and material Business Map after freeze; full BUILD/research stay gated. [`references/development-knowledge-accumulation.md`](./references/development-knowledge-accumulation.md)

仅在用户显式要求 workflow、bounded recovery 或持久化，任务确需跨会话恢复，或存在多个需要正式 ownership、持续写入与恢复协调的 work units 时请求 Managed Workflow admission。进入该 branch 后，读取 [`references/managed-workflow-trigger.md`](./references/managed-workflow-trigger.md)；需要 secure snapshot 的平台判定时再读 [`references/platform-support.md`](./references/platform-support.md)。

Initial scope 后，非 trivial Direct 任务发现首个 safe-overlap helper 就立即 spawn，Main 继续；写 worker 仅在 concrete scope 不相交时并行。临时委派不触发 Managed Workflow；详见 [`references/temporary-delegation.md`](./references/temporary-delegation.md)。

## 5. Verification Gate

完成状态只由 Verification Gate 决定。Gate 使用实际命令、exit code、captured/truncated output、deterministic oracle、风险相关 mapping、最终 Scope audit 和适当的 review。标准 test/lint/typecheck/build 的 exit code 可以是权威 oracle；截断输出在不影响 oracle 时只产生 warning。

合法状态只有：

```text
pass | partial | blocked | unverified | waived_by_user
```

非零退出、timeout、无有效 oracle、`no_touch`/仓库越界、真实无关修改或最终结果无法验证时不得 `pass`。遇到高风险 review、验证生成新 Diff、非标准 oracle 或独立 reviewer 要求时，读取 [`references/verification-routing.md`](./references/verification-routing.md)。

## 6. Final Reporting

简短报告实际结果/范围、验证状态、跳过项与 residual risk；仅在用户授权时报告 publish 结果。最终可见行必须是在报告完成时采样的 Host-local `系统时间：YYYY-MM-DD HH:MM:SS ±HH:MM`，其后无内容。

Direct Execution 不为了证明收尾而创建 context、artifact、task id、完整计划或知识记录。Managed Workflow 只将摘要、handoff、manifest 和 links 写入 `CONTEXT_ROOT`；raw logs、trace、截图、录屏、JSON dump 和二进制证据写入 `ARTIFACT_ROOT`。知识只在材料稳定且有来源时提出 proposal，不自动宣称为 verified knowledge。

## Canonical implementations

分支规则只有在对应条件成立时，才按 `../registry/context-pointers.json` 中本 Skill 的
`load_when` 选择单个 reference；不得启动时 read-all。

- Scope Lock: `internal-runtime/scope-lock/`
- Test evidence discovery: `internal-runtime/test-evidence/`
- Policy: `internal-modules/wuyong-policy-enforcer/`
- Verification: `internal-modules/wuyong-verification-gate/`
- Managed persistence/resume: `wuyong-workflow-runtime/` and `internal-modules/wuyong-task-context/`
- Artifact/provenance: `internal-modules/wuyong-artifact-provenance/`

历史架构只进入 changelog，不参与当前路由。Registry 仅登记需要 lazy-load 的内部能力；普通 Python package、schema、validator 和 adapter 不为目录整齐而注册。
