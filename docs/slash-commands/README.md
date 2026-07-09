---
summary: "Mouse Skill slash command 模板索引和同步说明。"
read_when:
  - "更新 slash command 模板"
  - "同步 ~/.codex/prompts"
  - "设计常用任务入口"
---

# Slash Commands

这些文件是 Codex prompt 模板源，不是新的公开 skill 入口。`wuyong-task-wizard` 仍然是唯一公开任务入口。

可用模板：

- `/pickup`：恢复当前上下文，输出 2-3 个下一步动作。
- `/handoff`：生成交接摘要，覆盖 scope/status、working tree、branch/PR、进程、检查、风险。
- `/closeout-review`：调用 `wuyong-codereview` 并整理 final evidence。
- `/skill-audit`：运行 skill 工程化校验和路由描述审计。

同步到 Codex prompts：

```bash
python3 scripts/sync_codex_prompts.py --dry-run
python3 scripts/sync_codex_prompts.py --install
```

默认目标是 `~/.codex/prompts`。同名目标已存在且内容不同会跳过，除非显式 `--force`。
