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
| `control-only` | 成功 no-op 的兼容/显式检查，不创建 artifact；`no-runtime-artifact` |
| `contract-required` | 需要 active-slice runtime contract |
| `full-runtime` | 需要 state、waves、resume 或 bounded recovery |
| `blocked` | Path/Policy/必要 contract 不满足；失败且零写 |

Direct Execution 不要求一次 `control-only` admission。只有 `contract-required|full-runtime` 才可初始化 project-local roots 和 runtime artifacts。
Direct/non-managed 与 Managed `control-only` 是仅有的成功 no-op；`blocked` 或
`route-not-ok` 必须返回失败并保持零写，不能降级成成功 no-op。

## Current Snapshot

当 `task_persistence_required=true` 且 admission 为
`contract-required|full-runtime` 时，workflow-runtime 通过内部
`wuyong-task-context` provider 维护唯一当前快照：

```text
<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

首次保存必须 exclusive create；后续 checkpoint 使用最近成功 save/resume 返回的
`revision` 与完整 Markdown `digest` 做 CAS。候选先完整校验并 flush/fsync，再在
`snapshot/` 内原子替换；成功后不保留 backup/history，失败时旧 current snapshot
保持可恢复。

快照只保存恢复必需的 bounded Markdown summary、受限 control block 和 cleaned
artifact links。raw evidence、terminal transcript、trace、截图、完整 JSON dump 与
secret 不得进入 `codex_context`。缺少安全 POSIX 文件原语时持久化 fail closed，不使用
用户目录或环境 root fallback。

Direct/non-managed 与 `control-only` 作为成功 no-op，不加载 task-context、不创建
snapshot。`blocked` 或 `route-not-ok` 同样不加载、不创建，但其结果必须失败。
`large-playdown`、`takeover` 等 route 名称本身不构成持久化授权。

`admit-route` 的 checkpoint context
`--route-packet/--implementation-root/--project-slug/--task-id` 必须 all-or-none；完全
不提供时保留旧 admission wrapper exact 结构，提供时追加 exact
`wuyong-checkpoint-admission/v1`。该 envelope 使用 domain-separated canonical JSON
SHA-256 绑定 root、project/task、route、Slice Contract、intent 和嵌套 admission v2
decision。内部 driver `wuyong-wizard-context-checkpoint/v3` 从 canonical state path、
安全重读并验证的 state/admission 自动物化 exact
`wuyong-workflow-checkpoint-binding/v1`，绑定 workflow/run/slice/status 与 admission
digest，再验证 state path/bytes digest 及完整 identity 链后生成 snapshot write
receipt。`--workflow-binding` 仅是可选 exact 一致性审计输入；生产调用方无需手工拼装。

snapshot 新写 schema 为 `wuyong-project-task-context/v4`。v3 只允许
resume/list/validate；迁移必须用新的 v1 admission、driver 自动物化的 binding、v3 receipt 和 v3
revision + 完整 Markdown digest 做 bound CAS，成功后写出 v4。无绑定 direct save 不得
改写 v3。

## Runtime Contract

复杂 workflow contract 至少绑定 active slice、allowed root/files、no-touch、verification command、done/stop 条件、work units、dependencies、serialization/verifier waves、evidence policy 和 `artifact_policy: artifact-root-only`。普通 planner 内容不能被猜成 executable action。

真实 delegation 由 `wuyong-runtime-foundation.spawn-driver` 完成；无真实 `runtime_agent_id|spawn_call_id` 不得声称 used。worker 不 commit、不 push。
同会话角色扮演或 role checklist 不能冒充真实 delegation 或完成证据。

Foundation `runtime init-run` 生成 `run_id`；持久化的非 dry-run `spawn plan` 生成
`spawn_request_id` / `assignment_id`，Workflow 在 bind 前补入
`result_reference`。这五个已登记字段是 authoritative binding；dry-run identity 不可
bind。dispatch 先通过 Foundation bind，再镜像 workflow assignment ledger。worker
result 必须精确匹配五字段，并让 `runtime_agent_id` 与 `spawn_call_id` 在 dispatch、
reattach、terminal event 与 result 中始终严格二选一。

ingest 先通过 Foundation CAS，成功后才允许写 workflow completion/cache。bind 失败
零执行、零镜像；ingest 失败保留既有 inflight assignment 供 reconciliation，但
completion/cache 零写。完全相同的 bind replay 仅在 inflight 期间幂等；result replay
必须重放原始 incoming JSON bytes，规范化存档不是 replay payload。任一 mismatch 或
legacy unbound inflight/result 均 fail closed。终态后仅 `runtime_agent_id` 可串行
复用，`spawn_call_id` 不可复用。

真实 subagent 不可用时默认记录 `delegation_decision: single_agent_fallback`，由当前 owner 串行执行 ready work units；这不会降低 Verification Gate、Path Conflict 或 Evidence 要求。只有用户或 contract 明确声明 `real_parallel_required=true` 时，无法形成或证明真实并行才返回 `blocked`。该硬条件至少要求两个不同 assignment 和 runtime identity、依赖独立且路径无冲突的 work units，以及可信 `started_at` / `ended_at` 所证明的执行区间重叠；单个 Agent 或串行委派不满足。

`minimum_assignment_count: 2`，`single_agent_is_not_real_parallel: true`。

## Foundation 与 Persistence

本 skill 按需消费 runtime-core、spawn-driver、agent-result-cache、runner primitives 和 feature-gated worktree-adapter。runner primitives 只能执行固定确定性 primitive，不运行任意 AI 生成脚本。

raw workflow state/evidence 写 ARTIFACT_ROOT；CONTEXT_ROOT 只写摘要、manifest、handoff、
唯一 current snapshot 与 cleaned links。agent-result-cache 是 evidence input，不是
completion claim。

canonical workflow state 的项目相对路径固定为：

```text
codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json
```

每次 resume/list/validate 都必须重新打开该文件，确认不超过 16 MiB、是 regular file、
不是 symlink，完成 inode revalidation，并对本次读取的 bytes 重算 SHA-256。state
顶层校验 `workflow_id`、`run_id`、`slice_id`；其 canonical path/bytes digest 同时被
workflow binding、admission、v4 snapshot 和 receipt 约束，跨
project/task/route/slice/workflow/run/state namespace 的 replay 或替换必须在写入前
失败且零持久化。

这些 digest 是无密钥 SHA-256 完整性绑定，不是数字签名、HMAC、nonce 或 freshness
证明；无法认证能整体重写 packet/state 并重算 digest 的攻击者，也不单独阻止同一 exact
binding 的旧 packet。边界内 replay 控制还依赖 canonical namespace、secure
revalidation、不可持久化 receipt 与 CAS；外部真实性需要独立可信签名/attestation。
receipt 只是 fail-closed API discipline / accidental-misuse guard，不是同进程
tamper-resistant capability；任意同进程 Python introspection / `object.__setattr__`
属于信任边界内。

## Bounded Recovery

loop 默认并硬上限 `max_iterations: 10`，使用 `same_failure_limit: 3`、`no_progress_limit: 2`，并保留 stop/check、failure fingerprint、unknown-outcome reconciliation、evidence links 和 circuit breaker。生产、凭据、不可逆操作、commit/push/publish、Path/Policy/Security block 与业务冲突不得自动重试。

状态机、route packet、cache、worker summary、checker 或 exit 0 只形成 verification candidate。`completion_authority: Verification Gate`。

workflow state 的 `status=closed_done` / `completion_decision=done` 与 snapshot 的完成
词汇不是直接等同。只有 snapshot 同时满足 `status=completed|closed`、
`validation.status=pass`、`validation.completion_decision=completed`、
`validation.pending=[]`、`blockers=[]` 且
`validation.acceptance_matrix[*].status` 全部为 `pass`，映射才成立。

持久化的命令结果使用 `output_captured` 表示输出已被完整性受控地捕获；该字段不表示输出
语义已经检查。只有退出码满足命令合同、`output_captured=true` 且确定性解析器或同进程
Host Verifier 给出非空 `oracle_type` 与 `oracle_status=pass`，且
`output_truncated=false` 时，该命令才可支持 Gate 的 `pass` 决定。截断输出、缺少 oracle
或 `oracle_status=unverified|fail` 均不得因退出码为 0 而升级为 `pass`。

## Resume 与 Evidence

resume 先校验唯一 current snapshot 的 project/task binding、revision、完整 digest 和
workspace drift，再按上述 canonical path 重新打开并复验 workflow state 的大小、文件
类型、symlink、inode identity、SHA-256 与顶层 workflow/run/slice identity，然后复验
contract、path boundary、work-unit terminal state、result/evidence links 和 unresolved
conflict。list/validate 也必须执行相同 state revalidation。repair 只能修复安全派生状态，
不能修改原始 evidence，也不得从 backup/history 猜测恢复状态。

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
