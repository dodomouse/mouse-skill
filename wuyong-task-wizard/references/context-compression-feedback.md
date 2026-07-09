# Context Compression Feedback

`wuyong-task-wizard` 的任务执行、恢复和健康检查可以读取 TACO-inspired cleaning 后的 observation summary，但必须保留 raw artifact 追溯入口。

## Feedback Protocol

如果用户或 agent 表示以下含义：

- 压缩隐藏了关键信息。
- 需要完整输出、raw output、完整日志或更多上下文。
- 摘要不足以判断 PASS / FAIL。
- 后续命令是在重新打开被压缩的日志或错误详情。

本轮必须输出：

```text
compression_feedback: need_full_output
compression_status: needs_full_output | session_renewal_recommended | session_renewal_required
raw_artifact: <ARTIFACT_ROOT path or manifest link>
```

同时说明：compression is not deletion，raw evidence remains in `ARTIFACT_ROOT`。

## Loading Rules

- 默认读取 compressed Markdown summary，不读取 raw giant body。
- gate、诊断、bugfix 或用户纠错需要细节时，按 artifact link 读取 raw evidence。
- 两次压缩后，如果任务还没有进入安全 closeout，应进入 Session Renewal Gate，并输出 `session_renewal_recommended` 或 `session_renewal_required`。
- 如果用户要求 full output 或指出压缩丢失关键信息，优先 raw artifact recovery；当前阶段仍是实现、验证、发布、大 diff、Supervisor / broker / worker 协调等高风险阶段时，优先 session renewal。
- 每一次任务产出写入 `CONTEXT_ROOT` 或 `KNOWLEDGE_ROOT` proposal 前，都必须记录 TACO cleaning / redaction / compression status；缺失状态时 Runtime Output Sync Gate 必须 blocked。
- confidence below threshold disables rule。
- new or modified rules are proposals unless user authorizes persistence。
- `CONTEXT_ROOT` receives compressed Markdown only。CONTEXT_ROOT receives compressed Markdown only.

## User-Facing Behavior

wizard 不新增菜单项。它只在启动、执行、验证或 closeout 中显示短小状态：

```text
[CONTEXT-COMPRESSION]
status: compressed | preserved_due_to_error | needs_full_output | session_renewal_recommended | session_renewal_required | not_needed | blocked
raw_artifact: ...
must_obey: compressed summary is not pass evidence when details are missing
```

当 `Session Renewal Gate` 输出 recommended / required 时，wizard 只生成 handoff、刷新 task-context、处理 lease transition；不得自动执行 `/new`，不得自动启动新的 Codex，也不得操控 tmux / terminal / browser 创建新会话。旧会话打印的新会话恢复提示只能是：

```text
/new

使用 $wuyong-task-wizard <task_no>
```

旧会话不得附加复杂恢复语义、gate 清单、handoff 加载细节或 lease / process / worker 盘点说明。新会话收到 `使用 $wuyong-task-wizard <task_no>` 后，由 task_no resume protocol 内置处理 session-renewal-handoff，并输出 `[SESSION-RENEWAL-RESUME-STATUS]`。compressed summary 不足以作为 PASS / completed 证据，raw artifact link 必须保留。
