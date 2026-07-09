# Context Compression Policy

`wuyong-closeout-sync` 在收尾时检查 TACO-inspired observational context compression 是否符合证据边界。

## Core Rules

- raw evidence remains in `ARTIFACT_ROOT`。
- `CONTEXT_ROOT` receives compressed Markdown only。
- `KNOWLEDGE_ROOT` receives proposal-only records unless numbered confirmation promotes verified knowledge。
- every runtime output must carry TACO cleaning status before it is counted as synced。
- compression is not deletion；压缩摘要必须能追溯 raw artifact。
- 如果 missing detail is detected，输出 compression feedback，标记 `need_full_output`，并链接 raw artifact。
- confidence below threshold disables rule。
- new or modified rules are proposals unless user authorizes persistence。

## Closeout Status

closeout report 必须为本轮 observation compression 标记一个状态：

```text
compression_status: not_needed | compressed | preserved_due_to_error | needs_full_output | blocked
```

- `not_needed`：没有大型 terminal / worker / test / artifact listing 输出需要压缩。
- `compressed`：已写压缩 Markdown 摘要，并保留 raw artifact link。
- `preserved_due_to_error`：检测到 error/failure/traceback/exception/fatal 等风险，未压缩正文。
- `needs_full_output`：用户或 agent 表示压缩隐藏了关键信息，需要查看 raw artifact。
- `blocked`：缺少 raw artifact、路径未授权、无法确认安全边界或存在敏感材料风险。

## Closeout Checklist

1. 检查 raw output 是否已经进入显式 `ARTIFACT_ROOT`。
2. 检查 `CONTEXT_ROOT` 中是否只写 Markdown 摘要、manifest 和 artifact links。
3. 检查 compression event 是否只包含 metadata，不含 raw body。
4. 如果存在 `need_full_output`，不要把压缩摘要当作 PASS 依据。
5. 如果发现可复用规则，只生成 rule proposal 或 `KNOWLEDGE_ROOT` proposal，等待用户授权。
