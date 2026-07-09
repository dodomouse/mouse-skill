---
summary: "生成下一位 Codex/agent 可接手的简短 handoff。"
read_when:
  - "准备交接任务"
  - "写 task-context handoff"
---

# /handoff

目标：生成可审查、可恢复、不过载的任务交接摘要。

包含：

- scope/status
- working tree 和当前分支/PR
- running processes 或 codexmgr/tmux 状态
- tests/checks 及最近结果
- changed files 和未提交风险
- next steps
- risks/gotchas

如果 task-context 可用且已授权写入，把压缩摘要写入对应上下文记录；raw logs、完整 stdout/stderr、截图、trace 和 JSON 留在 `ARTIFACT_ROOT`。
