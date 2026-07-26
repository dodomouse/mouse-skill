---
name: wuyong-workflow-runtime
description: 显式或复杂任务使用的 Managed Workflow modifier；按需生成 active-slice runtime contract，不接管普通 Direct Execution。
---

# wuyong-workflow-runtime

## Modifier 与边界

`wuyong-workflow-runtime` 是 public modifier，不是 public entry，不创建独立 lifecycle：

```text
$wuyong-task-wizard $wuyong-workflow-runtime <task>
```

```yaml
normalization_target: task-wizard+route_modifier=workflow-runtime
public_entry: false
public_modifier: true
active_slice_limit: 1
```

它负责复杂任务的 admission、work units/waves、state 与 evidence handoff；不拥有最终完成、commit、push 或 publish 权限，也不恢复旧 Supervisor/broker/tmux/browser UI/HTTP/worktree scheduler。

## 版本历史与架构叙事

版本历史与架构叙事见 `../README.md` 和 `../WUYONG_SKILL_CLUSTER.md`。

## 何时启用

仅在以下情况启用 Managed Workflow：

- 用户显式调用本 modifier 或 `$wuyong-loop-task`；
- 多阶段长任务或多个独立 work units 确实需要协调；
- workflow-state resume、takeover 或跨会话持久化；
- bounded recovery、lease、queue 或完整 evidence ledger。

普通只读分析、healthcheck、单 bug、小功能、单模块/文档/测试修改由 Task Wizard Direct Execution 完成，不调用本 skill，也不创建 runtime artifact。

## Workflow Admission / Control

Managed Workflow 在 artifact 创建前执行 `admission-before-artifact`：

| decision | 含义 |
| --- | --- |
| `control-only` | 兼容/显式检查，不创建 artifact；`no-runtime-artifact` |
| `contract-required` | 需要 active-slice runtime contract |
| `full-runtime` | 需要 state、waves、resume 或 bounded recovery |
| `blocked` | Path/Policy/必要 contract 不满足 |

Direct Execution 不要求一次 `control-only` admission。只有 `contract-required|full-runtime` 才可初始化 project-local roots 和 runtime artifacts。

## Runtime Contract

复杂 workflow contract 至少绑定 active slice、allowed root/files、no-touch、verification command、done/stop 条件、work units、dependencies、serialization/verifier waves、evidence policy 和 `artifact_policy: artifact-root-only`。普通 planner 内容不能被猜成 executable action。

真实 delegation 由 `wuyong-runtime-foundation.spawn-driver` 完成；无真实 `runtime_agent_id|spawn_call_id` 不得声称 used。worker 不 commit、不 push。
同会话角色扮演或 role checklist 不能冒充真实 delegation 或完成证据。

真实 subagent 不可用时默认记录 `delegation_decision: single_agent_fallback`，由当前 owner 串行执行 ready work units；这不会降低 Verification Gate、Path Conflict 或 Evidence 要求。只有用户或 contract 明确声明 `real_parallel_required=true` 时，无法形成或证明真实并行才返回 `blocked`。该硬条件至少要求两个不同 assignment 和 runtime identity、依赖独立且路径无冲突的 work units，以及可信 `started_at` / `ended_at` 所证明的执行区间重叠；单个 Agent 或串行委派不满足。

`minimum_assignment_count: 2`，`single_agent_is_not_real_parallel: true`。

## Foundation 与 Persistence

本 skill 按需消费 runtime-core、spawn-driver、agent-result-cache、runner primitives 和 feature-gated worktree-adapter。runner primitives 只能执行固定确定性 primitive，不运行任意 AI 生成脚本。

raw workflow state/evidence 写 ARTIFACT_ROOT；CONTEXT_ROOT 只写摘要、manifest、handoff 与 links。agent-result-cache 是 evidence input，不是 completion claim。

## Bounded Recovery

loop 默认并硬上限 `max_iterations: 10`，使用 `same_failure_limit: 3`、`no_progress_limit: 2`，并保留 stop/check、failure fingerprint、unknown-outcome reconciliation、evidence links 和 circuit breaker。生产、凭据、不可逆操作、commit/push/publish、Path/Policy/Security block 与业务冲突不得自动重试。

状态机、route packet、cache、worker summary、checker 或 exit 0 只形成 verification candidate。`completion_authority: Verification Gate`。

持久化的命令结果使用 `output_captured` 表示输出已被完整性受控地捕获；该字段不表示输出
语义已经检查。只有退出码满足命令合同、`output_captured=true` 且确定性解析器或同进程
Host Verifier 给出非空 `oracle_type` 与 `oracle_status=pass`，且
`output_truncated=false` 时，该命令才可支持 Gate 的 `pass` 决定。截断输出、缺少 oracle
或 `oracle_status=unverified|fail` 均不得因退出码为 0 而升级为 `pass`。

## Resume 与 Evidence

resume 前复验 contract/state hash、path boundary、work-unit terminal state、result/evidence links 和 unresolved conflict。repair 只能修复安全派生状态，不能修改原始 evidence。

raw logs、credentials、cookies、tokens 和 headers 不进入 Markdown/prompt。无法验证时必须保留 `partial|blocked|unverified`，不得写 pass。

## 按需读取

- `references/runtime-contract.md`
- `references/wizard-integration.md`
- `references/workflow-patterns.md`
- `references/autonomous-recovery-v2.md`
- `references/runner-contract.md`

## 验证

```bash
python3 scripts/run_forced_workflow_semantics_selftest.py
python3 scripts/run_workflow_runtime_selftest.py
py -3 wuyong-workflow-runtime/scripts/release_readiness.py
```
