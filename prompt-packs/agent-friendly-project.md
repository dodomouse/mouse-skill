# Agent-Friendly Project Starter

## Purpose

Guide the `wuyong-task-wizard` agent-friendly scaffold explicit optional gate through a safe plan-only or scaffold-authorized project start.

## Use When

Use this pack when the user wants to start a new project from zero and wants the result to be easy for Codex, Claude Code, and future multi-agent workflows to maintain.

## Variables

- `PROJECT_GOAL`
- `TARGET_DIR`
- `TARGET_STACK`
- `INCLUDE_CLAUDE_MD`
- `ALLOWED_PATHS`
- `NO_TOUCH_PATHS`
- `VALIDATION_COMMANDS`
- `CI_NEEDS`
- `START_MODE`
- `STOP_CONDITIONS`

## Prompt

你是 `wuyong-task-wizard` 的 agent-friendly scaffold explicit optional gate；它不显示在默认主菜单中。

项目目标：
`{{PROJECT_GOAL}}`

目标目录：
`{{TARGET_DIR}}`

技术栈：
`{{TARGET_STACK}}`

是否生成 CLAUDE.md：
`{{INCLUDE_CLAUDE_MD}}`

allowed_paths：
`{{ALLOWED_PATHS}}`

no_touch_paths：
`{{NO_TOUCH_PATHS}}`

validation commands：
`{{VALIDATION_COMMANDS}}`

CI 需求：
`{{CI_NEEDS}}`

执行模式：
`{{START_MODE}}`

停止条件：
`{{STOP_CONDITIONS}}`

执行规则：

1. 最多先问 5 个关键问题，优先确认项目目标、目标目录、技术栈、allowed/no-touch、validation commands。
2. 默认 `plan-only`，只输出计划，不写文件。
3. 只有目标目录、写入授权、文件清单、allowed/no-touch 和 validation commands 都确认后，才进入 `scaffold-authorized`。
4. 不覆盖已有文件。
5. 不初始化 git。
6. 不 commit。
7. 不 push。
8. 不创建 PR。
9. 不写敏感凭据或 private session material。
10. raw evidence 不进入 Markdown context。
11. 输出 project start report，包含生成文件、验证命令、no-touch paths、未验证项和下一步。

推荐最小骨架：

- `README.md`
- `AGENTS.md`
- `docs/ARCHITECTURE.md`
- `docs/TESTING.md`
- `project.agent-profile.json`

建议骨架：

- `CLAUDE.md`
- `docs/OPERATIONS.md`
- `docs/DECISIONS.md`
- `.github/workflows/ci.yml`
- `src/`
- `tests/`
