---
name: wuyong-workflow-runtime
description: Managed Workflow 的确定性持久化、结构化 assignment、有界恢复、冲突检查和结果对账能力；仅由 Wizard 按需准入。
---

# wuyong-workflow-runtime

## 边界

本能力不是独立任务入口。`wuyong-task-wizard` 仅在用户显式要求持久化或 bounded recovery、需要跨会话恢复，或存在多个需要正式 ownership、持续写入与恢复协调的 work units 时准入。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
public_entry: false
normalization_target: task-wizard+route_modifier=workflow-runtime
direct_execution_runtime_loaded: false
direct_execution_artifacts_created: false
```

普通 Direct Execution 不调用 admission、不加载 Task Context，也不创建 task id、Managed snapshot 或
workflow state。Wizard 的通用 Session Store 会独立使用 `codex_context/wizard-sessions` 与
`codex_artifact/wizard-sessions` 保存最近三组 bounded archive；它不属于本 runtime，也不提供恢复权限。
Direct Execution 可以使用宿主原生 temporary subagents 并行完成可安全重叠的只读调查、互不冲突的实现或验证；这种临时委派不等于 Managed Workflow，也不改变上述零 Managed-state 合同。

## Managed Admission

状态只允许：

- `control-only`：兼容性 no-op，零持久化；
- `contract-required`：结构化 work-unit admission 已满足；
- `full-runtime`：需要 project-local state、resume 或 bounded recovery；
- `blocked`：路径、Policy 或 admission 边界不满足，fail closed 且零 Managed-state 写入；Wizard 仍在其
  独立 bounded session archive 中记录 blocked 摘要。

Managed admission 的确定性校验覆盖 work-unit `dependencies`、`allowed_paths`、`no_touch`、`acceptance`、`verification`、`ownership` 与 `budget`。模型负责生成 work units；runtime 只校验、持久化和推进状态，不教授普通任务拆分、计划或角色分工。

只有 `contract-required|full-runtime` 可初始化 project-local roots。route 名称或复杂度标签本身不构成持久化授权。

## Persistence 与恢复

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`CONTEXT_ROOT` 只保存摘要、handoff、manifest 和 artifact links；raw logs、trace、截图、视频、JSON dump 与二进制证据只写 `ARTIFACT_ROOT`。状态写入必须使用 secure control-file read、atomic replace、CAS、canonical current snapshot 和 fail-closed persistence；Windows 与 POSIX 使用各自的安全路径实现。

Runtime 保留 lease / 并发保护、failure fingerprint、path ownership 冲突检查、worker identity、artifact links、unknown-outcome reconciliation 与 result reconciliation。Resume 只读取、校验 canonical snapshot 并回到 Wizard 生命周期，不建立第二套状态机。

## 结构化 Assignment

Host adapter 只消费结构化 dispatch input 和 assignment envelope。每个 Host 报告的派发必须绑定唯一 `assignment_id`、work-unit ownership、验收条件，以及作为 identity reference 的 `runtime_agent_id|spawn_call_id`。Runtime 校验引用的结构、不可变性和结果绑定，但不认证 caller provenance，也不把引用存在视为 Host attestation。并行目标是在正确性与 Scope containment 之后最小化 wall-clock：可安全重叠的工作应并行，只串行真实依赖边、共享写冲突或下一步定义所必需的前置结果。共享写路径必须串行；没有真实 delegation 能力时回退当前 agent 串行执行。
同一 Host worker identity 同时最多绑定一个 inflight assignment；该约束不是 runtime-wide 单 assignment 限制，不影响多个不冲突 ready work units 同时派发。
Wizard task tree 上限 5 且含 Main；Runtime 在 CAS 内最多保留 4 个 worker slots，非终态占槽，Host 在 spawn 前执行跨模式总上限。

Worker 不 commit、不 push，其结果也不是完成证据。未知执行结果必须进入 reconciliation，不能直接重试或声明成功。

## Bounded Recovery

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
threshold_semantics: advisory-recovery-signals
```

每轮记录 failure fingerprint、progress delta、artifact links 和 next action。`10/3/2` 仅触发“总结并在仍有新路径时继续 / 改变假设并深入检查 / 重新规划或收集新证据”，不再让普通本地可逆任务硬停。只有用户显式预算耗尽、未知的非幂等外部结果、production、payment、credential mutation 或不可逆外部操作才硬停。

实际预算仅在 Managed admission 物化，恢复复用同一 envelope；Direct Execution 不物化预算。来源、耗尽状态和绑定时间见 [Bounded Recovery](references/autonomous-recovery-v2.md)。

## 完成权威与按需读取

Workflow state、worker result、cache、loop stop 或 checkpoint 都不能替代 Verification Gate。完成仍需真实命令结果、Acceptance 与 Changed File 映射、Scope compliance 和必要的独立 Review。

分支规则只有在对应条件成立时，才按 `../registry/context-pointers.json` 中本 Skill 的
`load_when` 选择单个 reference；不得启动时 read-all。

验证入口：

```bash
python3 scripts/run_workflow_runtime_selftest.py.source
python3 wuyong-workflow-runtime/scripts/workflow_runtime_selftest.py
```
