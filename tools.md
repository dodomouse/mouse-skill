# Tools

本文件是 Mouse Skill 的本地能力目录。它记录可用工具和低成本入口，避免把工具细节塞进 `AGENTS.md`。

## Codex

- 用途：执行本仓库 skill 维护、代码修改、验证和 closeout。
- 入口：`wuyong-task-wizard` 是唯一公开任务入口。
- 边界：默认不 commit、不 push；不 force push。
- Windows TUI：`python3 scripts/codex_tui_keymap_guard.py --format json` 检查 `Ctrl+T` transcript overlay 是否已禁用；`.\install.ps1` 默认只检查和提示，不写用户配置；只有显式传入 `--fix-codex-tui-keymap` 才写入修复。

## CLI-Anything

- 用途：按任务需要调用本地 CLI。
- 边界：不自动安装；secret、token、cookie 不做 broad enumeration。

## superpowers

- 用途：本地 agent 工作流增强能力目录。
- 边界：只在用户或仓库规则明确需要时读取。

## ralph loop

- 用途：长期任务或 worker 循环的概念性编排参考。
- 边界：本仓库不把 tmux/browser 控制恢复成默认执行面。

## GitHub CLI

- 命令：`gh`
- 用途：issue、PR、CI、release 的精确字段查询。
- ???GitHub ???????? mirror / cache / batch query / backoff / targeted readback??????????? GitHub cache hygiene skill?

## task-context sqlite

- 入口：`wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py`
- 用途：6 位任务号、resume、lease、context links、task queue。
- 默认根：`$HOME/.wuyong/task-context`。

## codexmgr

- 路径：`codexmgr/`
- 用途：本地 Codex 进程和队列 metadata 控制面。
- 边界：metadata-only；不执行 shell/git/tmux/browser/commit/push。

## docs_list

- 命令：`python3 scripts/docs_list.py`
- 用途：按 `summary` / `read_when` 查找应读文档。
- 示例：`python3 scripts/docs_list.py --match "skill 安装"`

## validate_skills

- 命令：`python3 scripts/validate_skills.py`
- 用途：校验 skill front matter、名称唯一性、脚本可读/语法和 `agents/openai.yaml`。

## safe_commit

- 命令：`python3 scripts/safe_commit.py "message" file1 file2`
- 用途：只提交显式列出的文件，禁止 `git add .` 型误提交。
- 默认：commit 前运行 `validate_skills.py`；可用 `--skip-skill-validation` 显式跳过。

## wuyong-codereview

- 命令：`python3 wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/codex_review.py`
- 用途：closeout 前运行 advisory Codex review。
- 默认：不启用 yolo；只有 `--yolo` 或 `AISKILL_CODEX_REVIEW_YOLO=1` 才传危险 bypass。
