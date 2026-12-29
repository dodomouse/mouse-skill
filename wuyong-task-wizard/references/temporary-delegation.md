# 临时委派

Direct Execution 的 helper 复用 Main 的 `codex_context/wizard-sessions/<session_id>` 和
`codex_artifact/wizard-sessions/<session_id>`，不创建 task id、额外 session、Managed
snapshot 或工作流状态，不触发 Managed Workflow。

## 何时委派

- 默认 multi-agent。非 trivial 任务在 initial scope 后、深入调查前至少请求 1 个宿主原生 helper，本条即宿主所需授权。已有活跃 helper 计入。无独立写入时委派只读影响分析、验证或 diff 复核。单文件小改、纯问答、单处查证可单 Agent。
- 使用路由的 `parallelism.agent_preference`。明确拒绝或指定单 Agent 时不派生，强制评审改用自审和定向测试，用户明确要求独立评审或评审策略加载失败时除外。保持 `independent_review_required` 不变。
- `conflicting` 或 `unclear` 且 `preference_model_judgment_required=true` 时按最新明确指令判断。主题、引文和故障描述不算偏好。确认拒绝时报告单 Agent 执行。
- 只有独立调查、验证、必要评审、互不依赖的工作或用户明确请求才追加 helper。每次 spawn 前宿主按真实 live task-tree count 原子限流，余量为 `max(0,5-live_total)`。Main 占 1，Direct、Managed、验证和嵌套派生合计最多 4。

## 宿主与结果

- Codex 用 `spawn_agent`，Claude Code 用 `Agent`（旧版 `Task`），Gemini CLI 用已启用的同名子代理工具（如 `codebase_investigator`），Antigravity 用 `invoke_subagent`。用宿主提供的工具发现和释放能力。
- Host unknown 时轻量尝试一次。无工具或宿主不可用时报告并单 Agent 继续，真实并行是硬要求时不能宣称满足。只有宿主实际派生才记 active，非关键失败或超时只降低委派状态。无 A/B 时 speedup 为 `unverified`。
- Assignment 只列目标、读写范围、输出和阻塞依赖。Blocking readonly helper 也应尽早 spawn，仅在宿主确认且下一步确实依赖结果、无替代证据时等待。其他 Readonly helper 默认 non-blocking，`write_scope=[]`，无写租约。
- Writer 须有新 assignment 和具体 ownership。路径或 `resource_conflict_writer_ids` 冲突只串行相关 writer。Worker 不写 Maps，不 commit/push/publish，self-report 不是完成证据。Main 负责集成、验证、知识同步和范围审计。
- 若结论会改变下一步，交接可复查的文件位置或安全复现条件、预期与实测差异。争议点可交给已有只读助手找反例，不预告期望答案。主代理按[证据核对](evidence-checks.md)查看原物或安全复测。相同来源的多份摘要只算一份证据，不复制整段日志或私有推理。
