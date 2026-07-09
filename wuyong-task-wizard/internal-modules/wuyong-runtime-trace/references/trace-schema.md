# Runtime Trace Schema

Runtime trace 只记录事件索引和证据链接，不记录 raw payload。

必备字段：`tools_used`、`commands_run`、`files_read`、`files_written`、`agent_evidence`、`route_skill_evidence`、`policy_decisions`、`verification_evidence`、`blocked_items`、`raw_artifact_links`、`context_written`、`claim_evidence_map`。

`raw_artifact_links` 只能指向 ARTIFACT_ROOT 中的 raw evidence；Markdown summary 只能写 CONTEXT_ROOT。
