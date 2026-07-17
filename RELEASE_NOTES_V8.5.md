# Release Notes V8.5

## Event-Driven Agent Pool Refill

Slot-release 事件固定为 `completed|failed|closed|cancelled|cleaned`。`stale` 不直接释放 slot，必须先完成 cleanup 或 reattach；每次新派发还必须同时记录唯一 `assignment_id` 和真实 `runtime_agent_id` / `spawn_call_id`。

V8.5 将 wizard / canonical habit / Ultra 的持续补位从 wave 边界提示收紧为事件驱动 slot contract。任一 managed agent 完成、失败、关闭或 cleanup 进入终态时，立即释放一个 slot、重扫当前 active slice 的 ready queue 并补位，不等待同批其他 agents 或整个 wave 结束。

只要仍有 ready independent work units、active 数低于 effective target，且不存在 host capability、policy、dependency、path conflict、capacity、Serial Critical Section、verification bottleneck 或 contract violation 等允许降档原因，agent pool 必须恢复并保持 effective target。Ultra 仍保持 declared / concurrent / refill target 8、effective range 0..8 和 hard ceiling 8；不为凑数制造 work unit。

## Thread Reuse And Model Routing

- refill 优先通过 `followup_task` 复用刚进入终态的 idle agent thread，复用不可用时 fallback 到 `spawn_agent`。
- `runtime_agent_id` 是可复用线程身份；每次派发使用唯一、宿主可核验的 `assignment_id`。ready 与 inflight 分开记账，避免在刷新 delegation packet 时重复派发仍在运行的 work unit。
- 不得向仍在运行的 thread 追加第二个 work unit；终态 work unit 不得重复入队。
- 宿主支持模型路由时，复杂协调、integration、synthesis 和 independent verification 优先 `gpt-5.6`。
- 低风险、轻量、只读扫描可选 `gpt-5.6-terra`。
- 模型路由只是 scheduling hint；模型不可用或启动延迟不得成为 refill barrier，也不能替代 agent evidence 或 Verification Gate。

## Compatibility And Boundaries

- `$wuyong-task-wizard` 仍是唯一公开任务入口；`wuyong-habit-ultra` 仍归一化到 canonical `wuyong-habit + profile=ultra`。
- V8.5 不恢复 Supervisor、broker、bridge、tmux、browser UI、HTTP worker control plane 或旧 worktree scheduler。
- worker agents 仍不得 commit 或 push；force push 始终禁止。
- `runtime_agent_id` / `spawn_call_id` 只证明真实 delegation，任务完成权仍属于 Verification Gate。
- host 无真实 delegation，且既不能复用 idle thread 也不能通过 `spawn_agent` 补位时，必须记录 Downshift Record / `host_capability_required`，不得用角色扮演冒充满载。

## Verification Focus

回归验证必须覆盖：容量 3、8 个独立 work units 异步完成时，首批 3 个 agents 中任一终态都会在等待其他 active agents 前触发下一次 delegation；ready queue 未空时 active pool 保持 3，总计只执行 8 个唯一 work units；队列耗尽后停止补位，冲突、依赖、policy 或 host capacity 降档保持可审计。
