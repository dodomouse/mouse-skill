# Agent-Friendly Project Starter

## Purpose

Guide the `wuyong-task-wizard` agent-friendly scaffold explicit optional gate through a risk-driven, scaffold-authorized project start; plan-only is used only when explicitly requested or when a material safety boundary is unresolved. The internal `wuyong-task-init` Module reuses this no-overwrite, no-Git-side-effect contract for greenfield `initialize`; it does not create another public entry.

## Use When

Use this pack when the user wants to start a new project from zero and wants the result to be easy for Codex, Claude Code, and future multi-agent workflows to maintain.

For project-level `initialize|refresh|validate`, the Wizard may instead load internal
`wuyong-task-init`. This pack supplies only the greenfield scaffold boundary: it does not grant
project, code-map, business-map, `AGENTS.md`, product source, or Git 写入授权.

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

1. 用户明确请求 scaffold 且目标目录、范围和验收可从请求或仓库约定确定时，原始请求就是相应写入授权，直接进入 `scaffold-authorized`。
2. 只有目标目录不明、仓库外写入、no-touch 冲突或业务目标冲突会实质影响正确性/风险时才提出最小问题；不要为普通技术栈或文件细节重复确认。
3. 仅用户明确选择 `plan-only` 或高风险边界未解决时保持只读；不得把它作为所有 scaffold 的默认停点。
4. 不覆盖已有文件。
5. 不自动 git init。
6. 不自动 commit / push。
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
