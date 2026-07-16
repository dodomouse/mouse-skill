# Closeout Sync Matrix

本矩阵是 wuyong 化摘要，用于判断本轮任务结束前哪些文档层需要检查或提案。

| 变更类型 | 同步目标 |
| --- | --- |
| 新增 API / 路由 | AGENTS.md route list + README/docs integration + architecture |
| 新增环境变量 | AGENTS.md env list + runbook + integration docs |
| 新增数据模型 | AGENTS.md data notes + architecture data model |
| 新增用户流程 | README / docs / handoff |
| 新增大特性 | README + architecture + runbook + handoff |
| bug 修复 | changelog/handoff + evidence manifest + knowledge proposal |
| takeover 接管 | takeover report + handoff + context summary |
| playdown 阶段完成 | final summary + evidence manifest + docs sync proposal |
| Direct Execution | concise result + actual Verification Gate evidence；不强制持久化 |
| Managed/persisted task output | Runtime Output Sync Gate + CONTEXT_ROOT ledger + ARTIFACT_ROOT manifest + proposal-only knowledge record |
| 需归档的最终交付物 / 外部路径产物 | Final Output Persistence Gate + artifact copy/link；缺失时仅该持久化任务 `final_response_allowed: false` |
| terminal / worker / test / browser 大输出 | TACO-inspired cleaning status + raw artifact link + compressed Markdown summary + metadata-only event |
| 跨项目影响 | 上下游 docs proposal |

判断规则：

- README/docs 面向人类读者和下游接入者。
- AGENTS.md / CLAUDE.md 面向后续 agent。
- CONTEXT_ROOT 面向本轮过程记录，只写 summary、handoff、manifest 和 artifact links。
- ARTIFACT_ROOT 面向 raw evidence，不反向把 raw evidence 嵌入 Markdown-only context。
- KNOWLEDGE_ROOT 默认只生成 proposal，除非用户明确授权写入。
- 只有 Managed/persisted task 需要 runtime output record；Direct Execution 以当前命令输出和 exit code 作为验证证据。
- TACO-inspired cleaning 是写入 CONTEXT_ROOT / KNOWLEDGE_ROOT proposal 前的强制边界；没有 compression status、redaction status 或 raw artifact link 的产出只能标为 blocked / needs-review。
