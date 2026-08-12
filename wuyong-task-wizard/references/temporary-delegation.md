# Temporary delegation

只在 Direct Execution 实际考虑 subagent、Host capability、共享写串行化，或需要报告 overlap/activation evidence 时加载。临时委派不创建 task id、`codex_context` 或 `codex_artifact`。

- 可安全重叠且无共享写/资源冲突的 ready work 可以委派；真实依赖、共享写、不可并发外部操作和必须等待结果的边串行。
- Host capability 只有 `available|unavailable|unknown`。Route 只给出 eligibility/allowance；`active` 必须由真实 Host spawn observation 建立。
- `spawn_requested` 与 `spawn_observed` 分开。Contract-shaped interval 只证明 observation；只有宿主边界验证的 spawn evidence 才能设置 active。
- Assignment 只携带 Scope 派生的 goal、read/write scope 与紧凑 output contract；共享写路径确定性串行。
- Worker 不得 commit/push，worker result 不是 Verification/Completion evidence。
- Overlap 是 concurrency metric；没有可比较的 single-agent/treatment runs 时，speedup 保持 `unverified`。
