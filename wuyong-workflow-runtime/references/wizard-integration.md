# Wizard Integration

`wuyong-workflow-runtime` 是显式或复杂任务的 Managed Workflow modifier，不是普通 executable route 的 required admission/control engine，也不是 public entry/menu item。

## Canonical Calls

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

direct workflow call 归一化到 `task-wizard+route_modifier=workflow-runtime`，不创建独立 lifecycle。

## Direct 与 Managed

- Direct Execution：普通分析、healthcheck、单 bug、小功能、单模块/文档/测试修改。Task Wizard 直接执行，不调用 admission，不创建 runtime artifact。
- Managed Workflow：显式 modifier、多阶段长任务、持久化 resume、bounded loop 或多个需协调 work units。

## Workflow Admission / Control

Managed Workflow 使用 `workflow_wizard_bridge.py`，并坚持 `admission-before-artifact`：

- `control-only`：兼容检查，`no-runtime-artifact`；
- `contract-required`：建立 active-slice contract；
- `full-runtime`：建立 state/waves/evidence；
- `blocked`：必要边界缺失。

只有 active Slice Contract 可用后才启用 route skills。`branch_inference_status` 和 route packet 只描述路由，不替代 Verification Gate。

## Route Record

contract-required/full-runtime 可记录 route template、requested modifiers、normalized call、workflow control decision、pattern、foundation/contract status、safe-to-compile/delegate、provided inputs、`branch_inference_status`、packet paths 和 `execution_claim: not_executed`。

## Delegation Handoff

workflow 只描述真实 work units、owned paths、dependencies、acceptance 和 result reference，不声明 Habit profile、固定 Agent 数或 Full Load 目标。真实 delegation 由 Runtime Foundation 的 spawn driver 提供，并记录唯一 `assignment_id` 与 `runtime_agent_id|spawn_call_id`。

宿主没有真实 subagent 能力时，默认 `delegation_decision: single_agent_fallback`，由当前 owner 按依赖顺序串行执行；不得伪造 Agent evidence。只有用户或 contract 明确要求 `real_parallel_required=true` 时才因无法形成或证明至少两个不同 assignment/runtime identity、依赖独立、路径无冲突且执行区间重叠的真实委派返回 `blocked`；单个 Agent 不满足。

## Completion

route/resume/checkpoint packet、cache、worker/verifier result 和 loop stop 不能替代 Verification Gate。workflow 最多输出 completion candidate；真实命令输出、exit code、acceptance matrix 与无未解决 blocker 才能支持 done。

## Non-Goals

- 不让普通 Direct Execution 强制持久化。
- 不恢复旧 Supervisor/broker/worktree scheduler、tmux、browser UI 或 HTTP server。
- 不默认后台、external-agent-driver、网络、自动写入、commit 或 push。
