# Context Compression In Worker Results

Playdown Worker 可以在 `result.json` 或 Markdown report 中写 compressed observation summary，但 raw logs 仍然必须进入显式 `ARTIFACT_ROOT`。

## Worker Rules

- raw evidence remains in explicit `ARTIFACT_ROOT`；没有 `ARTIFACT_ROOT` 时 blocked。
- `CONTEXT_ROOT` receives compressed Markdown only。
- compression is not deletion。
- Worker result 可包含 `compressed_observation_summary`、`compression_status`、`applied_rules`、`raw_artifact`。
- Worker 不得把完整 terminal transcript、test full output、trace、HAR、screenshot 或 worker log 写入 Markdown-only context。

## Supervisor Gate Rules

- Supervisor gate 不得只依据压缩摘要判 PASS。
- 如果摘要含 `missing_full_output_warning` 或 `compression_status=needs_full_output`，必须读取 raw artifact 或标记 evidence gap。
- 检测到 error/failure/traceback/exception/fatal 时，输出应为 `preserved_due_to_error`，不能强压缩。
- confidence below threshold disables rule。
- new or modified rules are proposals unless user authorizes persistence。

## Feedback

如果 Worker、Supervisor、用户或 agent 发现压缩隐藏了关键信息：

```text
compression_feedback: need_full_output
compression_status: needs_full_output
raw_artifact: <path>
```

随后恢复读取 raw artifact，并把规则修改作为 proposal，不自动持久化。
