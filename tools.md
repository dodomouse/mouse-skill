# Tools

本文件是 Mouse Skill 的本地能力目录。它记录可用工具和低成本入口，避免把工具细节塞进 `AGENTS.md`。

## Codex

- 用途：执行本仓库 skill 维护、代码修改、验证和 closeout。
- 入口：`wuyong-task-wizard` 是唯一公开任务入口。
- 模型基线：`minimum_model_class: strong-agentic-coding-model`；优化目标为 `gpt-5.6-sol` 和 `stronger-successor-models`；弱模型仅 `best-effort`。
- Wizard 职责：`Instruction Analysis`、`Risk Classification`、`Authorization Boundary`、`Optional Runtime Admission`、`Verification Gate`、`Final Reporting`。
- Direct Execution：默认零可见/持久化计划、零例行确认、零 runtime artifact，由原生模型在当前工作区连续完成。
- 边界：默认不 commit、不 push；不 force push。
- Windows TUI：`python3 scripts/codex_tui_keymap_guard.py --format json` 检查 `Ctrl+T` transcript overlay 是否已禁用；`.\install.ps1` 默认只检查和提示，不写用户配置；只有显式传入 `--fix-codex-tui-keymap` 才写入修复。

## CLI-Anything

- 用途：按任务需要调用本地 CLI。
- 边界：不自动安装；secret、token、cookie 不做 broad enumeration。

## ralph loop

- 用途：长期任务或 worker 循环的概念性编排参考。
- 边界：本仓库不把 tmux/browser 控制恢复成默认执行面。

## GitHub CLI

- 命令：`gh`
- 用途：issue、PR、CI、release 的精确字段查询。
- 边界：优先 targeted readback；缓存、批量查询和重试必须保持结果来源可追溯。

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

## Test Evidence

- 路径：`wuyong-task-wizard/internal-runtime/test-evidence/`
- 用途：发现并复用项目原生测试目录、语言惯例、构建配置和 runner，建立 Source/Test Mapping，记录命令、完整退出码、Evidence 与 waiver。
- 边界：不规定固定 `test/` 根，不定义 TDD 或 bugfix 方法论；测试存在但未运行不算通过。

## Runtime Foundation

- 路径：`wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/`
- 用途：Optional Runtime Admission 后提供 worktree、真实委派、Owned Paths 冲突检查与结果 Evidence。
- 边界：只并发无共享写状态且路径不冲突的独立 work unit；无真实 subagent 能力时默认回退单 Agent 连续执行。

## safe_commit

- 命令：`python3 scripts/safe_commit.py "message" file1 file2`
- 用途：只提交显式列出的文件，禁止 `git add .` 型误提交。
- 默认：commit 前运行 `validate_skills.py`；可用 `--skip-skill-validation` 显式跳过。

## wuyong-codereview

- 命令：`python3 wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/codex_review.py`
- 用途：公共接口/协议/持久化、安全/权限、并发/资源生命周期、数据迁移、大范围跨模块重构、发布/合并准备或用户明确要求时，运行独立 Codex review。
- 边界：普通小改动由实施者自审；Reviewer 不拥有完成权限。
- 默认：不启用 yolo；只有 `--yolo` 或 `AISKILL_CODEX_REVIEW_YOLO=1` 才传危险 bypass。
