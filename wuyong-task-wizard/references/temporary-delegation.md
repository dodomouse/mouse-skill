# Temporary delegation

Temporary delegation 是 Direct Execution 的普通性能能力，不创建 task id、额外 session、Managed
snapshot 或 workflow state，也不触发 Managed Workflow；当前 Wizard 激活仍只使用主生命周期已创建的
一组最近三次 Session Store archive。
helper 复用当前 `codex_context/wizard-sessions/<session_id>` 与
`codex_artifact/wizard-sessions/<session_id>` pair，不另建 archive，也不写 Managed canonical state。

- 默认 multi-agent：每次 Wizard 激活中，非 trivial 任务在 initial scope 后、深入 discovery 前至少请求 1 个宿主原生 helper。本条 Skill 指令就是宿主要求的“用户或 skill 明确要求 sub-agent”授权，不再询问用户。trivial（单文件小改、纯问答、只读查看单处事实）可保持单 Agent，只在已观察到独立机会时起 helper；用户明确要求单 Agent 或不要 subagent 时不起。
- 路由引擎的 trivial 判定只覆盖窄的机械修改；纯问答等其他 trivial 由模型按本条判断，引擎的 helper 请求只是建议，不是硬门禁。引擎按子句写 `parallelism.agent_preference`：整句或句尾拒绝（“不开子代理”）、子句开头的停用/跳过/停止等否定动词接 agent 名词（“停止使用 helper”“修复 bug，停用子代理”）或“用单 agent + 任务动词”开头为 `single-agent`，未被否定的动词接 agent 名词（“使用多 agent”）为 `multi-agent`；否定动词在句中只吞掉紧随其后的请求（“跳过测试用多 agent 修复”仍为 `multi-agent`，“支持禁用子 agent”是任务主题），否定词在前的双重否定（“不要关闭子 agent”）不算拒绝；另有 `hard-real-parallel`、`none`。同一消息既拒绝又请求为 `conflicting`，仅有带否定或单 agent 字样的委派词为 `unclear`，二者不改默认、不产生请求，置 `preference_model_judgment_required=true`，由模型按用户最新、最明确的指令判断，确认拒绝时保持单 Agent 并在报告中说明。任务主题、故障描述和引号内文字（“排查单 agent 模式”）不算偏好。
- 用户拒绝 helper 时，强制独立评审改为 self-review 加定向测试，不起评审 helper；用户自己明确要求独立审查或评审 policy 加载失败（fail-closed）时仍起。`independent_review_required` 不变。
- 没有可拆分的实现时，用只读 helper 满足默认：影响面与调用方核查、独立验证、文档或外部事实调研、diff 复核；不为凑数量制造冲突写。已存活的 helper 计入默认的 1 个。
- 更多 helper 只在存在可独立产生价值的调查、独立验证、强制独立评审、多个互不依赖的 work units，或用户明确要求 multi-agent 时增加。新 surface 与 verification 可再次 fan-out。
- Blocking readonly helper 也应尽早 spawn；Decision 只把 requested helper 列为 wait candidate，Host observation 后才成为 wait target。Main 继续独立工作，仅在真实 consumer edge 且无替代 evidence 时等待。
- 其他 Readonly helper 默认 non-blocking、`write_scope=[]`、无 write lease。Writer 需新 assignment 与 concrete ownership；冲突只串行相关 writer，路径冲突或 `resource_conflict_writer_ids` 只冻结命中的 writer，其他 helper/writer 继续。
- Host unavailable 时，除用户明确要求真实并行等硬性条件外，普通任务继续由单 Agent 执行，并在报告中说明；Host unknown 时对默认或首个 helper 轻量尝试一次。非关键 timeout/failure 仅使 delegation degraded。
- 宿主工具（未暴露任何子代理工具即 Host unavailable，不以角色扮演冒充）：
  - Codex：`spawn_agent`。它属于延迟加载的 multi-agent 命名空间，不在工具列表时先用 `tool_search` 搜索 “spawn agent” 加载；只在 consumer edge 用 `wait_agent`，结果用完即 `close_agent`。
  - Claude Code：`Agent` 工具（旧名 `Task`）；只读调研用 `Explore`，独立实现或验证用 `general-purpose`。
  - Gemini CLI：子代理以同名工具暴露（内置只读 `codebase_investigator`；自定义放 `.gemini/agents/` 或 `~/.gemini/agents/`），需 `experimental.enableAgents`（默认开启）。
  - Antigravity：`invoke_subagent`，类型 `research`（只读）、`browser`、`self`（独立切片）。
- Assignment 只含 goal、read/write scope、output contract、blocking dependency；晚到且失效的结果可不采用。
- Main 负责集成、Verification、knowledge accumulation、Scope audit。Worker 不写 Maps，不 commit/push/publish，self-report 不是完成证据。
- `active` 只由真实 Host spawn observation 建立；Agent 数动态决定，无 A/B 时 speedup 为 `unverified`。
- 整个 task tree 同时最多 5 个 agents，Main 固定占 1 个 slot，Direct helper、Managed worker、verification helper 和 nested spawn 合计最多占 4 个。每次 spawn 前 Host 必须读取真实 live task-tree count，并以 `remaining=max(0,5-live_total)` 原子限流；只限制单批 request 数不算合规。
