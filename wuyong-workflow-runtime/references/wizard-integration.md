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

`wuyong-task-wizard` 始终是唯一公开入口；workflow-runtime 和内部
`wuyong-task-context` provider 都不得创建第二套公开 lifecycle。

## Workflow Admission / Control

Managed Workflow 使用 `workflow_wizard_bridge.py`，并坚持 `admission-before-artifact`：

- `control-only`：成功 no-op 的兼容检查，`no-runtime-artifact`；
- `contract-required`：建立 active-slice contract；
- `full-runtime`：建立 state/waves/evidence；
- `blocked`：必要边界缺失；失败且零写。

只有 `contract-required|full-runtime`、`task_persistence_required=true` 且边界满足后，
才加载 task-context 并创建
`<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md`。
首次保存为 exclusive create，后续使用最近 `revision` + 完整 Markdown `digest` 做
CAS 和安全原子替换。Direct/non-managed 与 `control-only` 是仅有的成功 no-op；
`blocked` 或 `route-not-ok` 必须失败且零写。route 名称本身不是持久化授权。

checkpoint context 四参数 `--route-packet`、`--implementation-root`、
`--project-slug`、`--task-id` 必须 all-or-none；缺省时 admission wrapper 保持旧 exact
结构，完整提供时新增 `wuyong-checkpoint-admission/v1`。其 domain-separated canonical
JSON SHA-256 绑定 canonical root、project/task、route packet/id、Slice Contract/id、
intent 与 admission v2 decision。driver `wuyong-wizard-context-checkpoint/v3` 从
canonical state path、安全重读并验证的 state/admission 自动物化 exact
`wuyong-workflow-checkpoint-binding/v1`，绑定 workflow/run/slice/status 与 admission
digest，再复验 state path/bytes digest 和整条 identity 链后生成不可持久化 receipt。
`--workflow-binding` 只作可选 exact 一致性审计；生产调用方无需手工拼装。
实际 checkpoint 入口是
`wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/wizard_context_checkpoint.py`；
最小输入顺序必须是：

```text
workflow_wizard_bridge.py admit-route + 完整 checkpoint context
  → bound ADMISSION.json
canonical workflow-state.json
  → 项目相对 state path + 本次 bytes SHA-256
wizard_context_checkpoint.py
  + ROUTE.json + ADMISSION.json + event/task + state path/SHA-256 + SNAPSHOT.json
  + 可选 workflow binding exact audit
  + 更新时成对提供 revision/full-Markdown-digest CAS
```

首次保存没有 CAS 参数；更新不得只传 revision 或 digest。调用方不能用手工 binding
替代 driver 对 canonical state/admission 的派生和复验。

当前新写 snapshot 是 `wuyong-project-task-context/v4`。v3 只读兼容
resume/list/validate；下一次写必须以新的 v1 admission、driver 自动物化的 binding/v3 receipt 和
v3 revision + 完整 Markdown digest 做 bound CAS，成功迁移为 v4。
v4 不提供向下改写；回滚必须保留原始 v4 快照，并恢复或继续运行兼容 v4 读取的代码。
旧 CLI、旧 schema 和手工覆盖都不得用于把 v4 重写为 v3。

Managed snapshot 引用的 workflow state 固定在 canonical 项目相对路径
`codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`。
每次 resume/list/validate 都重新打开该文件，确认不超过 16 MiB、是 regular file、
不是 symlink，完成 inode revalidation，并对本次读取的 bytes 重算 SHA-256。state
顶层校验 `workflow_id`、`run_id`、`slice_id`；canonical path/bytes digest 同时与
workflow binding、admission、v4 snapshot、receipt 核对。跨
project/task/route/slice/workflow/run/state namespace 的 replay 或替换必须在写入前
fail closed 且零持久化。

digest 是无密钥 SHA-256 完整性绑定，不是数字签名、HMAC、nonce 或 freshness 机制；
不能认证可整体改写所有输入的攻击者，也不能只靠 hash 阻断同一 exact binding 的旧
packet。当前边界还依赖 canonical namespace、secure revalidation、进程内 receipt 与
bound CAS；receipt 仅是 fail-closed API discipline / accidental-misuse guard，不是
同进程 tamper-resistant capability，任意 Python introspection /
`object.__setattr__` 位于信任边界内。外部真实性需要独立可信签名/attestation。

Workflow Runtime 2.3 的 Linux/Windows self-test 包含 agent-result-cache
store/lookup fixture，用于验证 Foundation 返回的
`run_id/spawn_request_id/work_unit_id/assignment_id/result_reference` 绑定字段保持不变且 cache
不宣称 `verified_completion`。这是 Foundation 结果合同的跨平台兼容回归，不是
Supervisor、broker、worker launcher、浏览器或网络控制面的扩展。

只有 active Slice Contract 可用后才启用 route skills。`branch_inference_status` 和 route packet 只描述路由，不替代 Verification Gate。

## Route Record

contract-required/full-runtime 可记录 route template、requested modifiers、normalized call、workflow control decision、pattern、foundation/contract status、safe-to-compile/delegate、provided inputs、`branch_inference_status`、packet paths 和 `execution_claim: not_executed`。

## Delegation Handoff

workflow 只描述真实 work units、owned paths、dependencies、acceptance 和 result reference，不声明 Habit profile、固定 Agent 数或 Full Load 目标。真实 delegation 由 Runtime Foundation 的 spawn driver 提供，并记录唯一 `assignment_id` 与 `runtime_agent_id|spawn_call_id`。

Foundation `runtime init-run` 生成 `run_id`；持久化非 dry-run plan 生成
`spawn_request_id` / `assignment_id`，Workflow 在 bind 前登记
`result_reference`。Workflow 必须复用这五个 authoritative binding 字段；dry-run
identity 不可 bind。dispatch 只有在 Foundation bind 成功后才能镜像 workflow ledger。
worker result 精确匹配五字段，且 identity 在 dispatch/reattach/terminal/result 全程
严格 XOR。

ingest 先通过 Foundation CAS，再写 workflow completion/cache。bind 失败时零执行、
零镜像；ingest 失败保留既有 inflight assignment，但 completion/cache 零写。相同 bind
仅在 inflight 期间幂等；result replay 必须重放原始 incoming JSON bytes，不能使用加入
规范化/cache 字段的最终存档。任何 mismatch 或 legacy unbound inflight/result 均
fail closed。终态后 `runtime_agent_id` 可串行复用，`spawn_call_id` 不可复用。

宿主没有真实 subagent 能力时，默认 `delegation_decision: single_agent_fallback`，由当前 owner 按依赖顺序串行执行；不得伪造 Agent evidence。只有用户或 contract 明确要求 `real_parallel_required=true` 时才因无法形成或证明至少两个不同 assignment/runtime identity、依赖独立、路径无冲突且执行区间重叠的真实委派返回 `blocked`；单个 Agent 不满足。

## Completion

route/resume/checkpoint packet、cache、worker/verifier result 和 loop stop 不能替代
Verification Gate。workflow 最多输出 completion candidate；真实命令输出、exit code、
acceptance matrix 与无未解决 blocker 才能支持 done。workflow runtime 的
`status=closed_done` / `completion_decision=done` 只有在 snapshot 同时满足
`status=completed|closed`、`validation.status=pass`、
`validation.completion_decision=completed`、`validation.pending=[]`、`blockers=[]`
且 acceptance matrix 全部 `pass` 后，才可映射为 snapshot 的完成终态。

## Non-Goals

- 不让普通 Direct Execution 强制持久化。
- 不从 backup/history、用户目录或环境 root 拼装 Managed resume。
- 不恢复旧 Supervisor/broker/worktree scheduler、tmux、browser UI 或 HTTP server。
- 不默认后台、external-agent-driver、网络、自动写入、commit 或 push。
