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

从用户指令和仓库事实中识别目标、Acceptance、硬约束、外部副作用和真实业务歧义。普通技术选择由模型原生决定；当前任务已经授权为完成目标所需的仓库内读取、修改、测试、构建、格式化、codegen 和本任务进程生命周期。只有缺少答案会实质改变业务结果，或涉及未请求的生产、支付、凭据、不可逆外部动作时才询问一个最小问题。

旧显式名称只按 [`internal-modules/legacy-invocation-map.json`](./internal-modules/legacy-invocation-map.json) 归一化。归一化不加载被删除组件、不创建 artifact、不增加确认、不恢复旧生命周期。`Superpowers` 只归一化为 `wizard-strict-execution`，不调用外部 provider。

## 2. Risk Classification

默认低风险 Direct Execution。以下边界提升风险并触发相应的确定性检查：

- 安全、认证、授权、凭据、生产环境或不可逆迁移；
- commit、push、publish、外部付费或仓库外写入；
- 公共 API、协议、持久化格式、并发、资源生命周期、状态机、数据迁移或大范围跨模块重构；
- raw browser credential、仓库外 knowledge/context root 或其他真实外部系统风险。

风险分类为验证深度和真正的外部边界提供信号；普通本地可逆工程动作默认已由当前任务授权。

## 3. Authorization Boundary

Scope Session 创建后，`task_scope_kernel`（目标、输出、用户验收、non-goals、用户约束和明确
`no_touch`）不可修改。执行中发现的验收项只能进入独立的 append-only
`derived_acceptance`，不能替换用户验收。必要 supporting file 不要求用户预授权，但最终必须有
Scope Runtime 验证过的结构化 live source、命令证据或 fresh Graph IR edge；自由文本 rationale
不能单独证明相关性。Graph/Map 仍按需 lazy-load，普通任务启动和普通 audit 不强制加载；stale
Graph evidence 只能作为 candidate，缺少 Map 时可由独立 live source evidence 确定性证明关联。
其中 `code_reference` 必须绑定声明的精确行或有界 span，并按 relation 验证该 span 内的 file/symbol
引用；目标只在文件其他位置出现不能形成 required-support 证据。

No Side Quest：只绑定派生验收而缺少用户 Acceptance 因果链的修改会降为 `unrelated_change` 并阻断；
scope pressure 和 contraction review 只产生零确认 advisory；没有可靠
关联证据的额外修改仍按 unrelated change 阻断。Completion Stop：新语义 Session 只有在全部用户
验收具有真实 PASS 证据、Verification PASS 且 Scope 无 blocker 时才完成并关闭；完成后停止继续
修改，关闭后的 update/audit 确定性拒绝。验证未执行或证据不足时停止写代码并转 `verify`；真实
验证/验收失败时允许且仅允许依据失败证据在同一 Kernel 内修复后重验，不把失败误当完成或扩围。
完成后新发现只能通过 append-only `follow_up_findings` 记录，保持 Session closed/stop，不能重开或
扩大已完成任务；除此以外的 closed-session update 和所有后续 audit 仍确定性拒绝。

任何写任务开始时创建轻量 Scope Session，记录真实 Git baseline、任务前 Dirty File、baseline file states、expected hints 与 `no_touch`。当前工作树是 authoritative workspace；Dirty File 可以继续修改，必要支持文件可以直接纳入实现。Scope Lock 不做写前文件审批，最终以 actual Git diff 自动分类 requested change、required support、test/verification support、generated/tool output 和 unrelated change。

真正高风险操作经过 `wuyong-policy-enforcer` 的确定性决策。Policy 的字段、分类和 `allow|block|needs_user_decision` 语义只在 Policy canonical schema/reference 中维护；Wizard 不复制第二套规则。Force push 和 PR 永久禁止；commit、push、publish、新分支、生产、支付、凭据导出和不可逆外部动作要求用户当前指令明确要求，但明确要求后不得二次确认。

## 4. Optional Runtime Admission

普通路径：

```text
理解目标 → 记录 workspace baseline → 原生执行 → final diff audit → 真实验证 → 简短报告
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

仅在用户显式要求 workflow、bounded recovery 或持久化，任务确需跨会话恢复，或存在多个需要正式 ownership、持续写入与恢复协调的 work units 时，才请求 Workflow Runtime admission。临时宿主委派不是 admission 信号；只有 admission 返回需要持久化的合同后，才允许加载 Task Context 或创建 project-local `codex_context` / `codex_artifact`。

Managed Workflow 的 CAS、lease、work-unit state、path conflict、worker identity、failure fingerprint、unknown outcome、artifact links 和 recovery 合同，以 `wuyong-workflow-runtime` 与 `wuyong-task-context` 的 canonical contract 为事实源。重复失败、无进展和迭代次数触发 re-plan，不是普通本地可逆工作的固定停止门。恢复别名只有 `$wuyong-task-resume [<task_id>]`，并且必须自动选择 dominant candidate、尽可能 reconcile workspace 后回到本生命周期。

委派只保留宿主边界：

```yaml
parallelism_objective: minimize_wall_clock_time
parallelize_safe_overlap: true
serialize_only_when_required: true
direct_temporary_delegation: true  # compatibility support flag, not activation evidence
temporary_delegation_requires_workflow: false
parallelism_policy: adaptive-safe-overlap
ready_now_analysis_required: true
shared_write_paths_require_serialization: true
host_without_delegation_falls_back_to_single_agent: true
worker_result_is_not_completion_evidence: true
worker_must_not_commit_or_push: true
```

建立 Scope Kernel 后，强模型原生判断“What work can safely start now?”，将结果轻量分为 `ready_now` 与受依赖阻塞的 work。除高置信 trivial 任务外，普通工程任务默认使用 `adaptive-safe-overlap`；“中型任务”、“跨模块”或“多 Agent”等词只是 positive hint，不是并行 eligibility 的事实源。Host available、存在两个以上有意义且可安全重叠的 ready work、并且没有共享写或资源冲突时，默认动作是请求 Direct temporary subagents，而不只是把委派视为可选优化。只有 work 本身 trivial、真实依赖或共享写/资源阻止重叠、Host 容量不可用，或委派与 context-transfer 开销明显大于预期 wall-clock 收益时才不请求；“单 Agent 也能做”、任务没有显式多 Agent 关键词或仅为了简单不能作为理由。不要为明显短于委派开销的 work 单独 spawn worker，也不使用固定秒数门槛。

Host capability 状态只有 `available|unavailable|unknown`，与 adaptive preference 分开。Route 只输出 temporary delegation 的策略 eligibility 与 Host allowance：`eligible` 表示非 trivial、非 Managed 且风险决策已 allow，`allowed` 还要求 Host available；`active` 不由 Route 声明，只能由真实 Host spawn 观测证据确立。Host unknown 保持 host-dependent，unavailable 仅回退 single agent；本地 checkout 存在 probe 代码不等于当前 Host binding 已验证。被 Policy 阻断的 route 不执行 ready-now 分析。

Direct 任务可在当前任务内存中记录 ephemeral ready-now decision、spawn request、Host observation 与 fallback reason，用于 debugging、telemetry 和报告；该记录不创建 task id、`codex_context` 或 `codex_artifact`。`spawn_requested` 与 `spawn_observed` 必须分开，caller 提供的 contract-shaped interval 只能证明 observation，不能证明 native activation；只有经过既有 native Host capability/attestation 边界验证的 spawn evidence 才能将 `temporary_delegation_active` 标为 true。真实 overlap 是 concurrency metric，不冒充 A/B wall-clock speedup；缺少可比 single-agent/parallel runs 时真实 Codex speedup 保持 `unverified`。

可安全同时开始的调查、实现和验证优先重叠；只串行关键依赖、共享写冲突、外部不可并发操作，或下一动作必须等待其结果的边。中大型任务有两个以上有意义的 ready work 时按上述条件默认请求并行，明确的单行 typo、单个文档更正、单配置值替换或无需调查的机械 rename 保持单 agent。任务推进后立即重新判断新解锁 work，不设置无必要的 wait-all barrier。临时 assignment 只携带从 Scope Kernel 派生的 goal、read/write scope 和紧凑 output contract；按 repo root、模块、query 或 Graph 子图分片，避免重复全仓扫描。已有 Map 是 context routing 加速器，不是并行门禁。

优先级固定为 Correctness、Scope containment、wall-clock completion time、token/compute efficiency。不同写路径可并行，共享写路径确定性串行；低成本只读 speculative work 可以并行，外部 mutation、不可逆动作和共享写禁止 speculative。Wizard 不定义固定 agent 数量、角色、cohort、profile、scheduler 或新的 Runtime 层。

## 5. Verification Gate

完成状态只由 Verification Gate 决定。Gate 使用实际命令、exit code、captured/truncated output、deterministic oracle、风险相关 mapping、最终 Scope audit 和适当的 review。标准 test/lint/typecheck/build 的 exit code 可以是权威 oracle；截断输出在不影响 oracle 时只产生 warning。

合法状态只有：

```text
pass | partial | blocked | unverified | waived_by_user
```

非零退出、timeout、无有效 oracle、`no_touch`/仓库越界、真实无关修改或最终结果无法验证时不得 `pass`。验证产生合法 snapshot/codegen/lock/formatter/golden 变化时重新分类并重跑受影响检查；不能因为 Diff hash 改变或缺少 opaque Host object 否决真实 PASS。高风险 review 在宿主可用时使用 fresh reviewer，否则 self-review、targeted tests 和风险说明；仅用户明确要求独立 reviewer 时硬阻断。

## 6. Final Reporting

面向用户简短报告：

- 实际结果和变更范围；
- 运行过的验证及其真实状态；
- 未解决问题、跳过项和 residual risk；
- 只有用户明确授权时才报告 commit、push 或 publish 结果。

Direct Execution 不为了证明收尾而创建 context、artifact、task id、完整计划或知识记录。Managed Workflow 只将摘要、handoff、manifest 和 links 写入 `CONTEXT_ROOT`；raw logs、trace、截图、录屏、JSON dump 和二进制证据写入 `ARTIFACT_ROOT`。知识只在材料稳定且有来源时提出 proposal，不自动宣称为 verified knowledge。

## Canonical implementations

- Scope Lock: `internal-runtime/scope-lock/`
- Test evidence discovery: `internal-runtime/test-evidence/`
- Policy: `internal-modules/wuyong-policy-enforcer/`
- Verification: `internal-modules/wuyong-verification-gate/`
- Managed persistence/resume: `wuyong-workflow-runtime/` and `internal-modules/wuyong-task-context/`
- Artifact/provenance: `internal-modules/wuyong-artifact-provenance/`

历史架构只进入 changelog，不参与当前路由。Registry 仅登记需要 lazy-load 的内部能力；普通 Python package、schema、validator 和 adapter 不为目录整齐而注册。
