# Temporary delegation

Temporary delegation 是 Direct Execution 的普通性能能力，不创建 task id、额外 session、Managed
snapshot 或 workflow state，也不触发 Managed Workflow；当前 Wizard 激活仍只使用主生命周期已创建的
一组最近三次 Session Store archive。
helper 复用当前 `codex_context/wizard-sessions/<session_id>` 与
`codex_artifact/wizard-sessions/<session_id>` pair，不另建 archive，也不写 Managed canonical state。

- 只在存在可独立产生价值的调查、独立验证、强制独立评审、多个互不依赖的 work units，或用户明确要求 multi-agent 时物化并 spawn helper。Initial scope 后尽早识别这些机会；trivial 与没有独立工作单元的任务可以保持单 Agent。新 surface 与 verification 可再次 fan-out。
- Blocking readonly helper 也应尽早 spawn；Decision 只把 requested helper 列为 wait candidate，Host observation 后才成为 wait target。Main 继续独立工作，仅在真实 consumer edge 且无替代 evidence 时等待。
- 其他 Readonly helper 默认 non-blocking、`write_scope=[]`、无 write lease。Writer 需新 assignment 与 concrete ownership；冲突只串行相关 writer，路径冲突或 `resource_conflict_writer_ids` 只冻结命中的 writer，其他 helper/writer 继续。
- Host unavailable 时，除用户明确要求真实并行等硬性条件外，普通任务继续由单 Agent 执行；Host unknown 只在已识别上述适用条件时对首个 helper 轻量尝试一次。非关键 timeout/failure 仅使 delegation degraded。
- Assignment 只含 goal、read/write scope、output contract、blocking dependency；晚到且失效的结果可不采用。
- Main 负责集成、Verification、knowledge accumulation、Scope audit。Worker 不写 Maps，不 commit/push/publish，self-report 不是完成证据。
- `active` 只由真实 Host spawn observation 建立；Agent 数动态决定，无 A/B 时 speedup 为 `unverified`。
- 整个 task tree 同时最多 5 个 agents，Main 固定占 1 个 slot，Direct helper、Managed worker、verification helper 和 nested spawn 合计最多占 4 个。每次 spawn 前 Host 必须读取真实 live task-tree count，并以 `remaining=max(0,5-live_total)` 原子限流；只限制单批 request 数不算合规。
