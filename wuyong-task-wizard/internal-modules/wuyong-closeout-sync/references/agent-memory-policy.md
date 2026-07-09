# Agent Memory Policy

## Codex

- 项目级指令优先 AGENTS.md。
- 没有独立 memory 文件系统。
- 不直接写全局 `~/.codex/AGENTS.md`，除非用户明确授权。
- 项目事实优先写项目 AGENTS.md 或 knowledge proposal。
- 项目级纠错规则优先生成项目 AGENTS.md proposal；真实写入前必须用户编号确认。

## Claude

- CLAUDE.md / memory 如存在可以纳入只读审计。
- 真实写入前必须确认路径、安全边界和用户授权。

## Correction Memory

- `wuyong-correction-memory` 借鉴 self-improvement 的 correction / error / feature 分流和 promotion 思路，但遵守 Wuyong 的 confirmation、safety notes 和 no-vendor 规则。
- correction ledger 记录“发生了什么错误、以后如何避免复犯”；knowledge proposal 记录“可脱离本次事件长期成立的稳定知识”。两者不能混用。
- correction ledger、knowledge proposal 和 verified knowledge 必须分离；缺少 `KNOWLEDGE_ROOT` 是 Knowledge Sink blocked reason，不得把 proposal-only 或 missing root 写成 synced / pass。
- 用户纠错可以成为 correction candidate，但未验证纠错不得写成 verified knowledge。
- project correction ledger、project AGENTS.md、README、docs、CONTEXT_ROOT、KNOWLEDGE_ROOT 或任何真实 memory 写入，都必须先确认路径、资料边界和用户编号授权。
- 不直接写全局 `~/.codex/AGENTS.md`，不强制创建 `.learnings/`，不安装 hook。
- correction memory 不保存 raw evidence、完整命令输出、截图、trace、JSON、secret、token、cookie、password、private_key 或敏感资料原文。
- 没有相关 correction memory 时，closeout 和 task wizard 输出 `none found`，不得捏造。

## Common

- Real project, private, or global memory writes require user confirmation.
- 敏感资料不得写入未授权 GitHub、未授权 context 或未授权知识库。
- 未验证事实不得写入 verified knowledge。
- 借鉴外部 self-improvement / extract-learnings 模式时，只吸收设计思想；第三方源码、hooks、模板和专有路径不得 vendor 到本仓。
