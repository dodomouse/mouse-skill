# Knowledge Distill

## Purpose

从 run summary、handoff、evidence manifest 和 artifact links 中提炼稳定知识，生成 knowledge-update-proposal。

## Use When

- 任务结束后需要整理可复用知识。
- 需要区分 verified、assumptions、not-knowledge。
- 需要保护 `KNOWLEDGE_ROOT` 和安全边界。

## Variables

- CONTEXT_ROOT
- ARTIFACT_ROOT
- KNOWLEDGE_ROOT
- RUN_SUMMARY
- EVIDENCE_MANIFEST

## Prompt

使用 `$wuyong-habit-lite`、`wizard ???? `wuyong-knowledge-distiller``、`wizard ???? `wuyong-knowledge-router``、`wizard ???? `wuyong-evidence-guardian``。

路径：

- `CONTEXT_ROOT={{CONTEXT_ROOT}}`
- `ARTIFACT_ROOT={{ARTIFACT_ROOT}}`
- `KNOWLEDGE_ROOT={{KNOWLEDGE_ROOT}}`

输入：

- `RUN_SUMMARY={{RUN_SUMMARY}}`
- `EVIDENCE_MANIFEST={{EVIDENCE_MANIFEST}}`

允许做：

- 读取 run summary、handoff、evidence manifest 和 artifact links。
- 提取候选知识。
- 按 verified / assumptions / not-knowledge 分类。
- 生成 knowledge-update-proposal。
- 交给 knowledge router 和 evidence guardian 审核。

禁止做：

- 不直接写 `KNOWLEDGE_ROOT`。
- 不把没有证据支撑的内容写入 verified。
- 不把 raw logs、截图、trace、JSON 写入长期知识库。
- 不把敏感资料写入未授权知识库。
- 不写 secret-like 内容到 proposal。
- 不写 raw evidence 到 Markdown-only context。
- 不执行 force push 或任何强推操作。

输出产物：

- knowledge-update-proposal。
- verified / assumptions / not-knowledge 分类。
- evidence links。
- review required。

验证方式：

- 每个 verified 条目必须绑定 evidence manifest 或 artifact links。
- assumptions 和 not-knowledge 必须单独列出。
- 若安全边界或证据不足，标记 blocked 或 unverified；不要把 partial 写成 pass。
