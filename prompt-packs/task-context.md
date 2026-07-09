# Task Context

## Purpose

内部管理 Wuyong 全局任务编号、task-record、run-record、resume-card、task-kb、lease、恢复协议和 closeout footer。

## Use When

- `wuyong-task-wizard` 新任务信息足够，需要分配 6 位任务编号。
- 用户输入 `使用 $wuyong-task-wizard 123456` 或 `$wuyong-task-wizard 123456`。
- 用户输入 `使用 $wuyong-task-context list`、`show`、`preflight`、`delete` 或 `restore` 管理任务索引和命令前置检查。
- closeout 需要打印任务编号和恢复命令。
- 恢复执行前需要检查 lease、Active Route Skills、Correction Memory Status 和 Habit Re-Entry Gate。

## Variables

- `TASK_CONTEXT_ACTION`
- `GLOBAL_TASK_NO`
- `TASK_CONTEXT_ROOT`
- `IMPLEMENTATION_ROOT`
- `CONTEXT_ROOT`
- `ARTIFACT_ROOT`
- `KNOWLEDGE_ROOT`
- `ALLOWED_PATHS`
- `NO_TOUCH_PATHS`
- `SAFETY_BOUNDARY`
- `ACTIVE_ROUTE_SKILLS`
- `CORRECTION_MEMORY_STATUS`
- `SELF_IMPROVING_PREFLIGHT`

## Prompt

执行 task context 内部动作：`{{TASK_CONTEXT_ACTION}}`。

任务编号：`{{GLOBAL_TASK_NO}}`

Roots:

- TASK_CONTEXT_ROOT: `{{TASK_CONTEXT_ROOT}}`
- IMPLEMENTATION_ROOT: `{{IMPLEMENTATION_ROOT}}`
- CONTEXT_ROOT: `{{CONTEXT_ROOT}}`
- ARTIFACT_ROOT: `{{ARTIFACT_ROOT}}`
- KNOWLEDGE_ROOT: `{{KNOWLEDGE_ROOT}}`

路径边界：

- allowed paths: `{{ALLOWED_PATHS}}`
- no-touch paths: `{{NO_TOUCH_PATHS}}`
- safety boundary: `{{SAFETY_BOUNDARY}}`

运行状态：

- Active Route Skills: `{{ACTIVE_ROUTE_SKILLS}}`
- Correction Memory Status: `{{CORRECTION_MEMORY_STATUS}}`
- Self-Improving Preflight: `{{SELF_IMPROVING_PREFLIGHT}}`

规则：

- 任务执行只作为 `wuyong-task-wizard` 内部能力，不新增公开菜单项；`list` / `show` / `delete` / `restore` 是 standalone 管理例外，只管理索引和 soft delete，不启动任务执行。
- 无编号启动时输出 `task_context_status: pending-allocation`。
- 有 6 位编号启动时进入 `# Task Resume`，不显示普通 6 项主菜单。
- 恢复默认先使用 `wuyong-context-budgeter` 生成 minimal bootstrap，只加载 task-record、resume-card、latest-run、lease 和 context-links，并输出 `resume_load_plan`；raw evidence、全量 task-kb、全部历史 run 和所有 skill 文档必须延迟加载。
- `resume_load_plan` 必须包含 mode、loaded_files、deferred_files、forbidden_loads、raw_evidence_loaded、task_kb_full_loaded、history_runs_loaded、estimated_bootstrap_bytes 和 next_on_demand_reads；`forbidden_loads` 必须包含 raw evidence、terminal transcript、screenshots、trace payloads、full task-kb、history runs、all skill docs 和 self-improving COLD archive。
- 恢复和同一任务命令 preflight 必须输出 Self-Improving Preflight：默认读取 `TASK_CONTEXT_ROOT/self-improving/memory.md` HOT 记忆、匹配 `projects/<project>.md` / `domains/<domain>.md` 的 WARM 记忆、最近 high priority corrections 和 unresolved errors；`archive/` COLD 记忆默认不加载。
- active lease 或 stale lease 不得直接继续执行；必须让用户选择只读查看、确认接管、生成接管报告或停止。
- 恢复执行前必须输出 Habit Re-Entry Gate，且 `previous_habit_status_reusable: false`。
- closeout footer 必须打印任务编号和 `使用 $wuyong-task-wizard <编号>`。
- 未显式指定 `TASK_CONTEXT_ROOT` 时，默认使用跨账号共享的 `$HOME/.wuyong/task-context`；Windows home fallback 必须能通过 `$env:USERPROFILE` 推导；不要硬编码某个 macOS 用户目录。legacy `CODEX_HOME/wuyong-task-context` 只作为 show/doctor 迁移候选或显式 `--scope codex-home` 使用。
- 显式指定 `TASK_CONTEXT_ROOT` 或 `WUYONG_TASK_CONTEXT_ROOT` 时，指定值默认是父目录；实际 root 必须是 `<指定目录>/wuyong-context-task/`。只有当显式路径本身已经是 `wuyong-task-context`、`wuyong-context-task`、`.wuyong-task-context`、`.wuyong-context-task`，或已有 `registry/` / `tasks/` 时，才直接使用该路径。
- closeout 前未分配 6 位编号时，仍必须输出 `—— Wuyong Task Context ——` footer，写明 `task_context_status: not_allocated`、`blocked_reason`、`resume_command: unavailable because no 6-digit task number was created` 和恢复限制。
- `TASK_CONTEXT_ROOT` 是全局轻量索引，不是项目上下文主体，也不得改成项目级；具体 handoff、run summary、evidence manifest、artifact links、task-kb、closeout sync report 和 knowledge proposal 必须写入项目级 `CONTEXT_ROOT/<project_slug>/tasks/<task_id>/`。
- `TASK_CONTEXT_ROOT` 不保存 raw evidence、secret、截图、trace、terminal transcript 或大型二进制证据。
- `TASK_CONTEXT_ROOT/self-improving/` 保存脱敏后的 memory / corrections / errors / feature requests / reflections；它仍然不能保存 raw evidence、secret、token、cookie、private key 或完整私密连接串。
- `task-kb` 位于 `CONTEXT_ROOT/<project_slug>/tasks/task-<编号>/task-kb/`。
- `KNOWLEDGE_ROOT` 默认只接收 proposal，真实写入需要用户编号确认。
- standalone 管理命令：
  - `list` 默认显示 managed tasks，`list --status deleted` 显示已 soft delete 的任务。
  - `resolve-runtime-roots --implementation-root <path> --ensure-project-roots --format json` 是 habit-lite/full standalone 和 wizard 都可复用的确定性 root helper；它不分配任务编号，`--no-ensure-project-roots` 只解析不创建，`--ensure-project-roots` 才创建项目级 `codex_context` / `codex_artifact` 和缺失的最小 README.md / AGENTS.md。
  - `init-project-runtime-roots --implementation-root <path> --project-slug <project_slug> --format json` 是 wizard Root Layout Decision Option 的执行命令，不是新的公开任务入口；它复用 root helper 解析项目级 context/artifact 和全局 knowledge，并非破坏性创建 wizard-compatible registry、templates、indexes、project skeleton、task/run skeleton、runtime-output-sync 和空 artifact manifest。
  - `show <task_no>` 只输出 task-record 摘要、roots、latest run、lease、context links 和 minimal resume_load_plan，不读取 raw evidence。
  - `preflight <task_no> --action <command>` 用于同一任务语境里的 shell / browser / tmux / 重启 / 测试命令前置检查；必须返回 `same_task_command_guard.guard_status: blocked_until_resume_gate`，并要求先输出 Task Context Status、Correction Memory Status、Habit Re-Entry Gate、Resume Execution Gate、Policy Decision Status 和 Progress Status。Progress Status 必须包含长等待返回后的 `long_wait_after_tool_return` 进度补报要求。
  - `delete <task_no>` 是 soft delete，只把状态改为 `deleted`、释放 active lease 索引并写 deleted index / events；不物理删除任务目录或 root 内容。
  - `restore <task_no>` 恢复 soft-deleted task；删除前若是 active/running，恢复为 `paused`。
- 新任务默认项目级 `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`，`ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`；启动 habit-lite/full 且写入策略允许时，非破坏性创建这两个目录并补写缺失的最小 README.md / AGENTS.md。`KNOWLEDGE_ROOT` 仍是全局长期知识库，默认 proposal-first，可写入 `<TASK_CONTEXT_ROOT>/config/root-defaults.json` 作为后续默认值。legacy 全局 context/artifact 只显示为 ignored，不参与新任务默认解析。
- `show` 只读，不创建目录；`resolve-runtime-roots --ensure-project-roots` 才创建项目级 root；`init-project-runtime-roots` 才初始化 wizard-compatible layout。helper 不写 raw evidence、不写 verified knowledge、不创建 `codex_knowledge`；只有 `create` 才分配 6 位任务编号并写 task-record / resume-card / run-record。

Helper 示例：

```bash
python3 wuyong-task-context/scripts/tool.py resolve-runtime-roots \
  --implementation-root <path> \
  --ensure-project-roots \
  --format json

python3 wuyong-task-context/scripts/tool.py init-project-runtime-roots \
  --implementation-root <path> \
  --project-slug <project_slug> \
  --task-id task-123456 \
  --run-id run-20260513-120000-jst \
  --format json
```
