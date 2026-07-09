# Shared Memory Template

`TASK_CONTEXT_ROOT/shared-memory/` 是多 Agent 共享上下文池，属于 `wuyong-task-context` 内部能力，不是新的用户入口。

目录只保存摘要、索引、manifest、links 和 metadata：

```text
shared-memory/
  README.md
  index.jsonl
  context-items.jsonl
  evidence-links.jsonl
  agent-findings.jsonl
  recall-requests.jsonl
  compression-events.jsonl
  dedupe-index.json
  hot.md
  warm.md
  cold-manifest.json
```

约束：

- raw evidence 仍在 `ARTIFACT_ROOT`。
- `hot.md` 是任务开始默认加载的短摘要。
- `warm.md` 由 context-budgeter 按 profile 命中后加载。
- `cold-manifest.json` 默认只读索引，不加载正文。
- `dedupe_key` 相同的内容不重复保存完整 item，只合并 `evidence_refs`。
- 需要细节时写 `recall-requests.jsonl`，再按 `artifact_link` 或 `source_reference` 召回原文。
