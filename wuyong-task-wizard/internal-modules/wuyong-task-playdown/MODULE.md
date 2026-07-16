---
name: wuyong-task-playdown
description: 当用户需要把大型工程、迁移、验证或长期推进任务拆成顺序 Slice Pipeline，并一次只激活一个可验收 slice 时使用。
---

# wuyong-task-playdown

`wuyong-task-playdown` 是 native Codex 的 Managed Workflow slice pipeline。它只在多阶段长任务、持久化恢复或确需协调多个 work units 时加载，不接管普通 Direct Execution。进入后一次激活一个 slice，默认在已授权仓库范围内连续推进；当前 active slice 内先区分 parallel work units 与 serial tasks，能并发的优先并发，确需串行的才 playdown。

## 优先入口

- Slice Contract：`wuyong-slice-contract`
- Pipeline schema：`references/schema.md`
- 任务计划：`references/task-plan.md`
- 安装：`scripts/install.sh` / `scripts/install.ps1`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 核心约束

- `IMPLEMENTATION_ROOT` 是实现根。
- `CONTEXT_ROOT` 只保存 Markdown 摘要、handoff、manifest 和 proposal。
- `ARTIFACT_ROOT` 保存 raw evidence。
- `KNOWLEDGE_ROOT` 默认只读和 proposal-first；不得自动写 verified knowledge。
- 默认跨 slice sequential gates；sequential only by default applies across slices；当前 active slice 内 parallel-first。
- 默认 one active slice at a time。
- 每次 slice 开始、完成、resume 或 checkpoint 时，必须输出完整 `Slice Progress Ledger`，列出全部 slices 和当前执行位置。
- 默认 auto-continue 为 `auto-within-contract`；用户原始工程请求已授权的 repo-scoped write slice 不需要逐 slice 二次确认。
- read-only 与已授权 write slices 在 `done` 后可自动继续。
- write slices 必须有 `allowed_files`、`no_touch`、`max_change_budget` 和 `verification_command`。
- failed / 验证失败 / blocked / unverified / out_of_scope 必须停止 pipeline。
- closeout-proposal 默认 proposal-only。
- 不自动 commit；no automatic commit。
- 不自动 push；no automatic push。
- 不自动 knowledge write；no automatic knowledge write。
- 多 agent、worker、broker、worktree 不能作为默认完成声明；但当前 active slice 有 2 个以上互不冲突 ready work units 时，必须优先通过 canonical `wuyong-habit` + spawn driver / workflow-runtime host-mediated route 并发执行。
- 正式 Playdown execution 默认使用 canonical `wuyong-habit` + `profile=full`；plan-only / 只读扫描 / 上下文整理 / 需求澄清阶段不启动 agent，普通执行 slice 可回落到 `profile=lite`。
- playdown 初始化时如果存在 `TASK_CONTEXT_ROOT`，必须初始化 `TASK_CONTEXT_ROOT/shared-memory/`，并把 `task_context_root` / `shared_memory_root` 写入 state。
- dispatch Worker 前必须生成 Context Intelligence agent-start 包：读取 `shared-memory/hot.md`、传递已知 `dedupe_key`、标记禁压项和 recall 要求。
- Worker 发现事实后必须写 `shared-memory/agent-findings.jsonl`；需要原文时写 `shared-memory/recall-requests.jsonl`；不得把 raw payload 写入 `TASK_CONTEXT_ROOT`。
- Supervisor 合并 Worker result 时必须按 `dedupe_key` 合并 `evidence_refs`，保留 `conflict` 字段，并把 summary-only high risk finding 交给 evidence gate。
- 如果当前 active slice 明确是大型全仓 code-map、接口 / 数据流全局分析、显式 ultra，或 `task.json` 指定 `execution_mode: ultra` / `parallelism_profile: adaptive-code-map`，当前单个 slice 必须进入 canonical `wuyong-habit` + `profile=ultra` planner。若无法启动或补位真实多 agents，必须输出 host capability、capacity、dependency、conflict、Serial Critical Section、verification bottleneck、contract violation 或 ready work units 不足的 Downshift Record。
- `wuyong-habit-lite`、`wuyong-habit-full` 是内部兼容 modules，`wuyong-habit-ultra` 是根级显式兼容入口；三者分别严格映射到 canonical `wuyong-habit` 的 `lite` / `full` / `ultra` profile，不维护独立 planner。
- profile 升降只影响当前 active slice，不永久改变整个 pipeline；Playdown 仍然一次只激活一个 slice，只有当前 slice `done` 才可进入下一 slice。
- ultra 不改变 one-shot Worker 和 Supervisor 单写者规则；Worker 仍只处理一个任务、写 result 后退出，且不得写 Supervisor 管理状态。

## Pipeline Schema

默认 pipeline：

1. `code-map`
2. `interface-design`
3. `vertical-slice`
4. `test-complement`
5. `closeout-proposal`

每个 pipeline item 必须包含：

- `slice_id`
- `slice_type`
- `primary_goal`
- `primary_output`
- `allowed_reads`
- `allowed_writes`
- `allowed_files`
- `no_touch`
- `max_change_budget`
- `verification_command`
- `done_when`
- `stop_when`
- `status`

每次 slice 生命周期事件必须输出 `Slice Progress Ledger`：

- `lifecycle_event`: `slice_start` / `slice_complete` / `resume` / `checkpoint`
- `pipeline_id`
- `current_slice_index`
- `total_slice_count`
- `current_slice_id`
- `current_slice_summary`
- `previous_slice_id`
- `next_slice_id`
- `may_advance_to_next_slice`
- `slices`: 完整 slice 列表；每项至少列 `slice_id`、`slice_type`、`primary_goal`、`primary_output`、`status`、`verification_summary` 和 `auto_continue_allowed`

## Auto-Continue Modes

- `manual-step`：只有高风险边界或用户明确要求逐步暂停时使用。
- `auto-readonly`：只读 pipeline 的兼容模式。
- `auto-within-contract`：默认模式；在原始 repo-scoped 工程授权和当前 Slice Contract 内自动写代码并验收。
- `full-auto-playdown`：多 slice 连续模式；不另行要求形式化确认，但每个 slice 仍必须通过 contract / verification / stop_when，高风险动作仍暂停。

### Runtime Foundation Integration

- Playdown 仍默认跨 slice sequential pipeline（cross-slice sequential pipeline）。
- `active_slice_limit` 仍为 1。
- Playdown 使用 `wuyong-runtime-foundation` runner primitives 表达流程：
  - sequential_pipeline
  - barrier_join
  - cache_lookup
  - cache_store
  - worktree_prepare
  - synthesize
  - closeout
- Playdown 不直接启动 agents；需要并发时交给 habit + spawn driver。
- Playdown 不直接创建 worktree；需要 branch / commit / candidate patch 隔离时交给 worktree adapter。
- Playdown 不直接缓存 agent results；交给 agent result cache。
- failed / blocked / unverified / out_of_scope 仍停止 pipeline。
- 不得跨 slices 并发。
- 不得借 runner primitives 恢复旧 broker / bridge。
- 当前 active slice 内如果用户显式调用 `$wuyong-habit-full`、`$wuyong-habit-ultra` 或 `$wuyong-workflow-runtime`，Playdown 必须把该信号交给 wizard 的 Delegation Decision Gate。
- 当前 active slice 命中显式 `$wuyong-habit-ultra`、`execution_mode: ultra` 或 adaptive-code-map profile 时，Playdown 必须把该 slice 交给 canonical `wuyong-habit + profile=ultra` planner；若 `spawn_decision` 不是 spawn / host-mediated delegation，必须保留 Downshift Record 和原因。
- 若 active slice 可拆成 2 个以上互不冲突 work units，必须 materialize work units，并优先交给 habit + spawn driver 或 workflow-runtime host-mediated route。
- worker 完成、cleanup、Serial Critical Section 退出或 resume 后，如果仍有 ready independent work units，必须重新计算 continuous_refill 并补充 agent pool；不能在首个子任务结束后退化为单 agent / single agent。
- 若最终 `no_spawn`，必须记录 Delegation Downshift Record，包括 host capability、materialized work units、effective target agent count 和 downshift reasons；不能静默退化为单 agent。

## 标准流程

1. 完整分析任务指令，先拆出 parallel work units 与 serial playdown tasks。
2. 把大任务拆成跨 slice 顺序 pipeline。
3. 为每个 pipeline item 生成 Slice Contract。
4. 只激活第一个 pending slice。
5. 在每个 slice 开始前输出 `Slice Progress Ledger`，包含完整 slices 列表和当前 slice 序号 / 总数。
6. 在 active slice 内 materialize ready independent work units，并通过 habit / workflow runtime 优先并发。
7. 如果当前 slice 是 read-only 且 `status=done`，可按 `auto-readonly` 进入下一个 read-only slice。
8. 进入 write slice 前，确认 `allowed_files`、`no_touch`、budget 和 verification。
9. 执行后运行 Verification Gate。
10. 每个 slice 完成收口后再次输出 `Slice Progress Ledger`，显示完成后的状态、是否可推进和下一 slice。
11. 只有 `status=done` 才能推进；其他状态立即停止。
12. closeout 只生成 proposal，除非用户单独授权写入。
13. 若当前 Worker task 使用 ultra，必须把 `ultra_agent_summary`、真实 `agent_evidence`、downshift reason、integration summary、verification summary 和 evidence manifest 写入 result。

## 按需读取

- `references/schema.md`：需要机器可读 pipeline schema 时读取。
- `references/task-plan.md`：需要输出任务计划时读取。
- `wuyong-task-wizard/internal-modules/wuyong-slice-contract/MODULE.md`：生成或检查单个 slice 时读取。

## 交付与验证

交付必须包含：

- Playdown Pipeline。
- Slice Progress Ledger。
- 当前 active slice 的 Slice Contract。
- Execution Gate。
- Verification Gate。
- Result Status。
- Next Action。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/self-test.sh
```
