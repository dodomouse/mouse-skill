---
name: wuyong-task-context
description: 内部任务上下文管理器：分配 6 位任务编号，维护 task/run/resume、lease、runtime roots 和 standalone 管理命令。
---

# wuyong-task-context

`wuyong-task-context` 是 `wuyong-task-wizard` 的内部支撑 skill。它同时负责解析 `TASK_CONTEXT_ROOT/self-improving/` 轻量记忆根，并在恢复 / 同任务命令 preflight 中输出 self-improving 加载摘要。普通任务入口仍然是：

```text
使用 $wuyong-task-wizard
使用 $wuyong-task-wizard 123456
```

同时保留一组轻量 standalone 管理命令，专门用于查看和恢复全局任务索引，不进入 wizard 菜单：

```text
使用 $wuyong-task-context list
使用 $wuyong-task-context show
使用 $wuyong-task-context show 123456
使用 $wuyong-task-context resolve-runtime-roots --implementation-root <path> --ensure-project-roots
使用 $wuyong-task-context init-project-runtime-roots --implementation-root <path> --project-slug <project_slug>
使用 $wuyong-task-context root-defaults doctor
使用 $wuyong-task-context root-defaults import --from-root <old_task_context_root> --keys knowledge_root --confirmed
使用 $wuyong-task-context import-root --from <old_task_context_root> --to <shared_task_context_root> --pause-active --dry-run
使用 $wuyong-task-context preflight 123456 --action "restart autotest"
使用 $wuyong-task-context record-output 123456 --run-id <run_id> --title "<产出标题>" --summary "<TACO cleaned summary>" --compression-status compressed
使用 $wuyong-task-context delete 123456
使用 $wuyong-task-context restore 123456
```

## 适用场景

- Wizard 新任务已经确认任务目标、路径与资料边界、安全边界、root 策略、权限、验收和停止条件，需要分配全局任务编号。
- Wizard 收尾、阶段结束或最终结束时，需要写入 checkpoint、刷新 resume-card / latest-run、打印任务编号和恢复命令。
- 另一个 Codex 输入 `$wuyong-task-wizard <6位编号>`，需要先通过 `wuyong-context-budgeter` 生成 minimal bootstrap 计划，读取 task-record、resume-card、latest-run、lease 和 context links，直接返回 roots、effective_config 和 resume_load_plan，再按需延迟读取 handoff、run summary、closeout、evidence manifest、artifact links 和 task-kb 条目。
- wuyong-task-wizard 触发 Session Renewal Gate，需要内部写入 `session-renewal-handoff.md`、刷新 resume-card/latest-run、记录 lease transition，并生成最短恢复命令。用户只需要在新会话输入 `使用 $wuyong-task-wizard <task_no>`。
- wuyong-task-wizard 需要在启动和 checkpoint 后连续读取后续任务时，task-context 支持在 `TASK_CONTEXT_ROOT/queue/task-queue.json` 保存无编号 inbox 队列，也支持在 `TASK_CONTEXT_ROOT/tasks/<task_no>/queue/task-queue.json` 保存任务内本地文件队列。队列是下一阶段输入，不是 completed / PASS / verified 证据。
- 需要检查 active / stale lease，避免并发写入。
- 用户只想查看当前运行环境 ROOT、被管理任务、软删除任务或恢复被 soft delete 的任务，不需要进入完整 wizard。

## 核心约束

- 任务编号是 6 位数字；公开显示 `123456`，内部 task_id 为 `task-123456`。
- `wuyong-context-budgeter` 是 task resume 的内部预算控制器；resume 输出必须包含 `resume_load_plan`，且默认 `mode: minimal`、`raw_evidence_loaded: false`、`task_kb_full_loaded: false`、`history_runs_loaded: false`。
- 未显式指定 `TASK_CONTEXT_ROOT` 时，默认使用跨账号共享 root：macOS / Linux 为 `$HOME/.wuyong/task-context`，Windows 为 `$HOME\.wuyong\task-context`。`CODEX_HOME/wuyong-task-context` 只作为 legacy 候选或显式 `--scope codex-home` 使用，账号切换不得改变默认任务索引。
- 不要硬编码某个 macOS 用户目录；Windows home fallback 必须能通过 `$env:USERPROFILE` 推导到共享 root。
- Windows 下显式父目录写法是 `$env:WUYONG_TASK_CONTEXT_ROOT\wuyong-context-task`；legacy profile-local 写法仍是 `$env:CODEX_HOME\wuyong-task-context`，仅用于迁移或显式 codex-home scope。
- 显式指定 `TASK_CONTEXT_ROOT` 或 `WUYONG_TASK_CONTEXT_ROOT` 时，该路径默认视为父目录；工具必须在其下创建 `wuyong-context-task/` 并把 registry、tasks、resume 和 lease 全部放入该子目录，避免直接污染项目根目录。
- 如果显式路径本身已经是 task context root，例如目录名是 `task-context`、`wuyong-task-context`、`wuyong-context-task`、`.task-context`、`.wuyong-task-context`、`.wuyong-context-task`，或目录内已有 `registry/` / `tasks/`，则直接使用该路径，不再追加子目录。
- `TASK_CONTEXT_ROOT` 只保存编号、参数快照、路径链接、resume 摘要、状态、route skill 状态、closeout footer 和 redacted summary。
- `TASK_CONTEXT_ROOT/self-improving/` 是默认 self-improving memory root，由 `wuyong-correction-memory` 管理 correction / error / feature request / reflection；task-context 只做只读 preflight 摘要，不直接晋升或删除记忆。
- `resume-card.md` 必须包含 roots、effective_config、allowed_paths、no_touch_paths、active guardrails 和 minimal `resume_load_plan` 摘要；不得嵌入 raw evidence payload、trace payload、terminal transcript 或 screenshot payload。
- `session-renewal-handoff.md` 是 checkpoint handoff，不是 closeout completed，不得声明 PASS / completed / verified。它只保存 compressed Markdown handoff summary、manifest / artifact links、下一步最小恢复动作和 forbidden next steps。
- `TASK_CONTEXT_ROOT` 是全局轻量索引，不是项目上下文主体，也不得改成项目级。具体 handoff、run summary、evidence manifest、artifact links、task-kb 和 closeout sync report 必须写入项目级 `CONTEXT_ROOT/<project_slug>/tasks/<task_id>/`。
- `TASK_CONTEXT_ROOT` 不保存 raw logs、截图、trace、terminal transcript、secret、大型二进制证据或未授权项目材料。
- raw evidence 进入当前工程 `ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`；Markdown 摘要、handoff、run summary、evidence manifest 进入当前工程 `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`。
- 每一次任务产出都必须通过 `record-output` 或等价动作生成 runtime sync 判定：raw evidence / full output 进入当前工程项目级 `ARTIFACT_ROOT/<project>/<task>/<run>/artifact-manifest.json`；cleaned summary、compressed observation、ledger、metadata-only gain summary、manifest 和 artifact links 进入当前工程项目级 `CONTEXT_ROOT/runtime-output-ledger.md` / `runtime-output-ledger.jsonl` 和当前 run `runtime-output-sync.md`。进入 wizard 路径时必须持久化到当前工程；只读 standalone 或无法确定当前工程时必须返回 planned paths、blocked reason 和 `runtime_output_sync_status: blocked`，不得声称已写入。
- `record-output` 只接受 TACO-inspired cleaning 后的 summary 和 compression status；不得用它写 raw body、secret、cookie、token、password、private key 或 terminal transcript 原文。
- RTK-inspired gain / rewrite / wrapper 能力是 Task Context 的内部输出同步辅助，不新增公开入口。gain 统计只读本地 event metadata，不联网、不 telemetry；rewrite planner 只能 suggest，不自动执行；`scripts/wuyong_observe.py` wrapper 只能显式调用，并且必须受 Policy Decision、Resume Gate、allowed_paths / no_touch_paths 和 root 授权约束。
- 不吸收 RTK hook install、telemetry、auto rewrite default 或 Rust CLI 产品形态；错误保真、exit code、stderr/stdout 语义和 full-output recovery 优先于 token saving。
- `task-kb` 位于 `CONTEXT_ROOT/<project_slug>/tasks/task-123456/task-kb/`，不是长期知识库。
- 长期知识默认先生成 `CONTEXT_ROOT` proposal artifact；`KNOWLEDGE_ROOT` 默认只接收 proposal index / metadata，真实写入和 verified 晋升前必须通过编号确认与既有 README / AGENTS 治理。
- 新任务默认项目级 `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`，`ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`；runtime root policy marker 是 `project-local-only-no-context-artifact-fallback`。`CONTEXT_ROOT` / `ARTIFACT_ROOT` 环境变量、显式外部 root 和 legacy global context/artifact root 只能作为 ignored diagnostics 显示，不能作为 wizard 持久化 fallback。使用 `$wuyong-task-wizard` 时必须非破坏性创建或更新这两个目录和运行状态；`KNOWLEDGE_ROOT` 仍是全局长期知识库，默认 proposal-first，可写入共享 task context root 的 `<TASK_CONTEXT_ROOT>/config/root-defaults.json`。
- `resolve-runtime-roots` 是 habit-lite/full standalone 和 wizard 都可以复用的确定性 root helper：它复用 `resolve_runtime_roots(...)` 解析当前工程项目级 context/artifact 与全局 knowledge；没有 `IMPLEMENTATION_ROOT` 时 context/artifact 保持 missing / blocked，不得 fallback 到环境变量或全局 root。只有带 `--ensure-project-roots` 时才复用 `ensure_project_runtime_roots(...)` 创建项目级 `codex_context` / `codex_artifact`；不分配 6 位任务编号、不写 raw evidence、不写 verified knowledge、不创建 `codex_knowledge`。
- `init-project-runtime-roots` 是 wizard-compatible layout 初始化命令，属于 wizard Root Layout Decision Option 的执行动作，不是新的公开任务入口，也不是 task-wizard 主菜单项。它复用 `resolve_runtime_roots(...)` 和 `ensure_project_runtime_roots(...)`，在项目级 `codex_context` / `codex_artifact` 下非破坏性创建 registry、templates、indexes、project skeleton、task/run skeleton、evidence manifest、artifact links、runtime-output-sync 和空 artifact manifest；不分配 6 位任务编号、不写 raw evidence、不写 verified knowledge、不创建 `codex_knowledge`、不覆盖已有 README.md / AGENTS.md。
- legacy 全局 `context_root` / `artifact_root` 可以从旧 `root-defaults.json` 读取并显示为 `legacy_global_context_root` / `legacy_global_artifact_root`，但新任务默认忽略，不能覆盖项目级 context/artifact root。
- `preflight <task_no> --action <command>` 是同一任务语境执行 shell / browser / tmux / 重启 / 测试命令前的硬检查。它会先执行 minimal resume bootstrap，并返回 `same_task_command_guard.guard_status: blocked_until_resume_gate`、必须打印的状态段和 progress contract；在 Task Context Status、Correction Memory Status、Habit Re-Entry Gate、Resume Execution Gate 和 Policy Decision Status 输出前，命令不得当作普通运维动作直接执行。progress contract 必须包含长等待返回后的 `long_wait_after_tool_return` 进度补报要求。
- `session-renewal <task_no>` 是 task-wizard 内部写入命令，不是用户需要记忆的恢复入口。它写入 session renewal checkpoint / handoff，并把 `session_renewal.status` 记录为 `handoff-written`。handoff 后 lease 可以 transition 到 `paused-for-session-renewal`、`handoff-pending` 或 `released`；默认使用 `paused-for-session-renewal`，让新会话恢复后先只读盘点 active process、worker、browser、tmux、broker task 和 lease，不得直接执行。
- `session-renewal <task_no>` 在 legacy compatibility 模式下同时写入 `TASK_CONTEXT_ROOT/tasks/<task_no>/session-launch-request.json`，供外部 launcher 读取。该文件只包含 `task_no`、最短恢复 prompt、cwd、roots、`minimal+handoff` 期望和 resume gate 前 blocked actions；不包含 raw evidence、完整聊天历史、terminal transcript，也不是 completed / PASS / verified 证据。`aiskill` 不读取该文件来自动启动 Codex，外部启动责任属于 `yongcodex` 等 launcher。
- 当 `YONGCODEX_SUPERVISED=1` 存在时，task/session context source of truth 是 yongcodex 项目级 context store。`wuyong-task-context` 只能作为 legacy standalone / compatibility helper 或只读参考；不得把自己声明为 supervised session source of truth，不得写 `session-launch-request.json` 作为主路径，不得管理 Codex child replacement。
- `YONGCODEX_SUPERVISED=1` 下，create / resume / preflight / lease / session-renewal / record-output 不得作为 supervised session source of truth。除非用户明确要求“使用旧 aiskill task-context / legacy task-context compatibility”，不得创建新的 aiskill task-context 任务编号，不得写 session launch request，不得管理 lease，不得管理 session replacement。确定性兼容开关是 `--legacy-task-context-compat` 或 `WUYONG_TASK_CONTEXT_LEGACY_COMPAT=1`；未显式启用时必须返回 blocked，并显示 `task_context_authority=delegated-to-yongcodex`、`legacy_aiskill_task_context_status=disabled-unless-explicit`、`context_store_owner: yongcodex`、`process_replacement_owner: yongcodex`。
- `YONGCODEX_SUPERVISED=1` 下，remote compact error retry / process replacement / checkpoint / handoff 由 yongcodex 管理。`wuyong-task-context` 不直接重试 remote compact API，不直接访问 ChatGPT backend compact endpoint，不启动 Codex，不写 raw terminal output 到 task context。
- 如果任务存在 `session_renewal.status=handoff-written`，resume protocol 的 `resume_load_plan.mode` 必须自动切换为 `minimal+handoff`：加载 task-record、resume-card、latest-run、lease、context-links 和 session-renewal-handoff summary；仍不加载 raw evidence、不加载 full task-kb、不加载全部历史 run、不加载全部 skill 文档。用户无需输入额外恢复 prompt；`使用 $wuyong-task-wizard <task_no>` 会自动读取 session renewal metadata。
- Task queue 使用 `task-queue.json`，状态为 `queued` / `reserved` / `running` / `done` / `blocked` / `skipped` / `cancelled`，并使用 `source=cli|html|unknown` 表示来源。wizard 启动时可以自动打开本地 Wizard 管理页；页面通过 `127.0.0.1`、随机 token 和单一已解析队列路径直接记录任务。CLI 追加项默认 `source=cli` 并优先于 HTML 追加项。wizard 只能在 checkpoint / closeout 后读取 `queued` 项并保留为 `reserved`，随后必须重新进入 resume/preflight、Habit Re-Entry Gate、Active Route Skills、Policy Decision 和 Verification Gate；这些 gate 通过前不得执行 shell、git、browser、tmux、写文件、测试、typecheck、build、commit 或 push。
- `TASK_CONTEXT_ROOT/codexmgr/codexmgr.sqlite3` 是 V6.2 新增的本地 Codex Manager 运行期进程管理 DB，用于记录 Codex process 注册、wizard / habit 状态、SQLite task queue、progress、result 和安全 control command metadata。它不替代 task-context 的 registry / tasks / lease / resume-card，也不保存 raw evidence、secret、terminal transcript、trace payload 或 screenshot payload；raw evidence 仍进入 `ARTIFACT_ROOT`，SQLite 只保存 metadata、summary 和 artifact links。
- `task-queue.json` 不得包含 raw logs、terminal transcript、screenshot、trace、secret、token、cookie、password、private key。raw evidence 仍进入 `ARTIFACT_ROOT`；队列只保存任务描述、优先级、状态、路径边界和验收摘要。
- `preflight` 还必须返回 `self_improving_preflight`：默认只读 HOT `memory.md`、当前 project WARM、当前 route/domain WARM、最近 high priority corrections 和 unresolved errors；COLD `archive/` 默认不加载。
- `delete` 是可恢复的 soft delete：只把 task-record 状态改为 `deleted`、释放 active lease 索引并写入 `deleted.index.jsonl` / events；不得物理删除 task directory、CONTEXT_ROOT、ARTIFACT_ROOT 或 KNOWLEDGE_ROOT 内容。
- `restore` 恢复 soft-deleted task。若删除前是 active/running，恢复后默认进入 `paused`，避免伪造 active lease。
- 存在敏感资料、secret、raw evidence 或未授权写入风险时，若 `TASK_CONTEXT_ROOT` 未被确认授权，只能写 redacted stub、阻塞或降级为当前对话输出。
- 不使用旧版固定项目归类字段；统一使用 `safety_boundary`、`unauthorized_write_risk`、`allowed_paths` 和 `no_touch_paths`。

## 标准流程

1. 解析 `TASK_CONTEXT_ROOT`：显式参数优先，其次 `WUYONG_TASK_CONTEXT_ROOT`，再是 `TASK_CONTEXT_ROOT`，最后使用 `$HOME/.wuyong/task-context` 共享默认值。`CODEX_HOME/wuyong-task-context` 仅作为 legacy 候选或显式 `--scope codex-home` 使用。显式参数和环境变量若是普通父目录，实际 root 解析为 `<指定目录>/wuyong-context-task/`。
2. `init-root` 初始化 registry、task index、active leases 和说明文件。
3. `create` 根据 task contract 分配 6 位编号，创建 task-record、run-record、resume-card、task-card、lease 和 context links。
4. Wizard closeout 或阶段结束时调用 `checkpoint` / `closeout` / `print-footer`；`checkpoint` 和 `closeout` 必须同步刷新 `resume-card.md`、`latest-run.json`、run `resume-summary.md` 和 closeout footer，并把恢复命令打印到最终输出末尾。
5. 用户输入 `$wuyong-task-wizard 123456` 时，wizard 先走 resume protocol，不显示普通 6 项主菜单。
6. resume protocol 先使用 `wuyong-context-budgeter`，默认只做 minimal bootstrap：读取 task-record、resume-card、latest-run、lease 和 context-links，直接返回 `TASK_CONTEXT_ROOT`、`IMPLEMENTATION_ROOT`、`CONTEXT_ROOT`、`ARTIFACT_ROOT`、`KNOWLEDGE_ROOT`、allowed paths、no-touch paths 和 `resume_load_plan`；raw evidence、全量 task-kb、历史 run 和所有 skill 文档必须延迟加载，不能作为恢复默认输入。
7. 执行 self-improving preflight：输出加载了哪些 HOT/WARM 文件、为什么加载、未加载 COLD、最近 unresolved errors 和 high priority corrections，以及本任务 must obey 摘要。
8. 检查 lease。active lease 不得直接继续执行；stale lease 必须说明依据并让用户选择只读、接管报告、确认接管或停止。
9. 选择恢复执行前必须先通过 Habit Re-Entry Gate，不能复用上一阶段 Habit Mode Status 作为 active 证据。

## Standalone show

- `show` 无任务编号时，只读展示当前运行环境 ROOT 信息：解析后的 `TASK_CONTEXT_ROOT`、当前 `IMPLEMENTATION_ROOT` 来源、项目级 `CONTEXT_ROOT` / `ARTIFACT_ROOT` 默认值、全局 `KNOWLEDGE_ROOT` 默认值、root_sources、root_scopes、存在性、managed task 数量和 `root-defaults.json` 路径。`show` 不创建项目 root。
- `show <task_no>` 保持原语义，展示指定任务的 task-record roots、effective_config、lease、context links 和 resume_load_plan。

## Runtime root helper

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py resolve-runtime-roots \
  --implementation-root <path> \
  --ensure-project-roots \
  --format json
```

- helper 可直接接收 `--implementation-root` / `--context-root` / `--artifact-root` / `--knowledge-root`，也可用 `--contract task-contract.json` 复用现有 contract 结构；显式参数优先于 contract 和环境变量。
- context/artifact 解析优先级固定为当前工程 `<IMPLEMENTATION_ROOT>/codex_context` 和 `<IMPLEMENTATION_ROOT>/codex_artifact`；显式 contract / CLI 参数、`CONTEXT_ROOT` / `ARTIFACT_ROOT` 环境变量和 legacy global context/artifact root 都只记录为 ignored override，不得改变 wizard 持久化落点。
- `KNOWLEDGE_ROOT` 缺失时继续使用 `KNOWLEDGE_ROOT` 环境变量或 active global `knowledge_root` 默认值；legacy global context/artifact 只显示，不参与新任务默认。
- `KNOWLEDGE_ROOT` 在共享 task context root defaults 中仍缺失时，helper 必须输出 `knowledge_root_status=missing`、`knowledge_proposal_possible=false`、`knowledge_proposal_blocked_reason=KNOWLEDGE_ROOT missing in shared task context root defaults` 和 `verified_knowledge_write_allowed=false`；不得把 missing / proposal-only 写成 synced、pass 或 verified。
- `CONTEXT_ROOT` 缺失且使用 `--no-ensure-project-roots` 时，helper 必须输出 `context_proposal_possible=false` 和 `context_proposal_blocked_reason`；只有目录已存在或显式 `--ensure-project-roots` 已成功时，context proposal 才可作为落点。
- `resolve-runtime-roots --no-ensure-project-roots` 和 `show` 都只读，不创建目录；只有 `--ensure-project-roots` 会非破坏性创建项目级 root 和缺失的最小 README.md / AGENTS.md。
- helper 不分配任务编号；只有 `create --contract ...` 才分配 6 位编号并写 task-record / resume-card / run-record。
- helper 不写 raw evidence、不写 verified knowledge、不创建 `codex_knowledge`。

## Root Defaults Doctor / Import

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py root-defaults doctor --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py root-defaults import \
  --from-root <old_task_context_root> \
  --keys knowledge_root \
  --confirmed \
  --format json
```

- `root-defaults doctor` 是只读诊断命令，用于区分共享 task context root 下 root-defaults 缺失、`KNOWLEDGE_ROOT` 为空和旧 `~/.codex/wuyong-task-context` / `CODEX_HOME/wuyong-task-context` 仍有历史配置或任务的 profile split。它只列出候选，不自动导入。
- doctor 至少扫描 `~/.codex/wuyong-task-context`、`$HOME/.codex/wuyong-task-context`、当前 `CODEX_HOME` 不是 `~/.codex` 时的 legacy 候选，以及 `WUYONG_TASK_CONTEXT_ROOT` / `TASK_CONTEXT_ROOT` 指向的不同 root。
- legacy candidate 只读字段包括 `task_context_root`、`root_defaults_path`、`root_defaults_status`、`knowledge_root`、`managed_task_count`、`source`、`usable_for_import` 和 `import_requires_confirmation=true`。
- `root-defaults import` 必须显式传 `--confirmed`；没有确认时返回 `blocked / needs_user_confirmation`。
- import 只允许导入 `knowledge_root`，不得导入 legacy `context_root` / `artifact_root` 到当前 active roots，也不得把旧 legacy context/artifact 自动迁移为新任务默认值。
- import 默认只写共享 task context root 的 `<TASK_CONTEXT_ROOT>/config/root-defaults.json` 路径记录，不创建 `KNOWLEDGE_ROOT` 目录，不写 verified knowledge。
- `import-root --from <old-root> --to <shared-root> --pause-active --dry-run` 预览旧 profile-local task context 到共享 root 的迁移；`--confirm import` 才执行。该命令只迁移 task registry、tasks、resume、self-improving memory 和 root-defaults 这类 task-context 内部文件，不读取、不复制 `auth.json`、token、cookie、session、private key 或 raw evidence；active / running lease 迁移后改为 paused，任务编号冲突只输出 conflict report，不覆盖目标。

## Wizard layout initialization

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots \
  --implementation-root <path> \
  --project-slug <project_slug> \
  --format json
```

带 task/run skeleton：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots \
  --implementation-root <path> \
  --project-slug <project_slug> \
  --task-id task-123456 \
  --run-id run-20260513-120000-jst \
  --format json
```

- 该命令初始化项目级 `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context` 和 `ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact` 的 wizard-compatible layout。
- 目录和文件只在缺失时创建；已有 README.md / AGENTS.md 或其他文件不得覆盖。
- `--dry-run` 只输出 planned_dirs / planned_files，不创建目录。
- 只有 `--task-id` 才创建 task skeleton；只有同时给 `--task-id` 和 `--run-id` 才创建 run skeleton。只有 `--run-id` 没有 `--task-id` 时必须 blocked。
- 命令不分配任务编号；只有 `create` 才分配 6 位编号。
- 命令不写 raw evidence、不写 knowledge verified 内容、不创建 `codex_knowledge`。legacy global context/artifact、环境变量 context/artifact 和显式外部 context/artifact 只显示为 ignored diagnostics，不参与 wizard 持久化解析。提交代码默认排除 `codex_context/` 和 `codex_artifact/`；只有明确授权提交 context/artifact，才可纳入已审查且在 allowed paths 内的运行态文件。

## 工具入口

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-root
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py create --contract task-contract.json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py resume 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py checkpoint 123456 --run-id run-20260504-153012-jst
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py record-output 123456 --run-id run-20260504-153012-jst --title "test result" --summary "cleaned summary" --compression-status compressed --artifact-path ARTIFACT_ROOT/logs/test.log
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py closeout 123456 --run-id run-20260504-153012-jst
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py print-footer 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py release-lease 123456 --run-id run-20260504-153012-jst
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py validate 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py list
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py list --status deleted --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py show
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py show 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py resolve-runtime-roots --implementation-root <path> --ensure-project-roots --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py resolve-runtime-roots --contract task-contract.json --no-ensure-project-roots --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <path> --project-slug <project_slug> --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <path> --project-slug <project_slug> --task-id task-123456 --run-id run-20260513-120000-jst --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py preflight 123456 --action "restart autotest"
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py delete 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py restore 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py root-defaults
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py root-defaults doctor --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py root-defaults import --from-root <old_task_context_root> --keys knowledge_root --confirmed --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py import-root --from <old_task_context_root> --to <shared_task_context_root> --pause-active --dry-run
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py import-root --from <old_task_context_root> --to <shared_task_context_root> --pause-active --confirm import
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py set-root-defaults --knowledge-root <path>
# Legacy display-only flags remain accepted but deprecated:
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py set-root-defaults --knowledge-root <path> --context-root <legacy-path> --artifact-root <legacy-path>

# Task queue is an internal wizard file protocol; use scripts/wizard_task_queue.py for deterministic validation/reservation:
python3 scripts/wizard_task_queue.py --task-context-root <TASK_CONTEXT_ROOT> open-editor
python3 scripts/wizard_task_queue.py --task-context-root <TASK_CONTEXT_ROOT> append --description "inbox 下一条任务"
python3 scripts/wizard_task_queue.py --task-context-root <TASK_CONTEXT_ROOT> --task-no 123456 init
python3 scripts/wizard_task_queue.py --task-context-root <TASK_CONTEXT_ROOT> --task-no 123456 append --description "任务内下一条任务"
python3 scripts/wizard_task_queue.py --task-context-root <TASK_CONTEXT_ROOT> --task-no 123456 reserve-next --run-id <run_id>
```

Windows:

```powershell
py -3 wuyong-task-context\scripts\tool.py resume 123456
```

## 输出要求

- 所有用户可见输出默认必须使用简体中文；只有专有名词以及必须保真的代码标识符、路径、命令、API 名称、字段名、用户原文引用和 raw evidence excerpt 可以保留原文。用户未明确要求英文时，不得输出英文生成性说明。
- Task Wizard Output 必须包含 `Task Context Status`。
- 同一任务命令 preflight 必须包含 `Self-Improving Preflight` 或等价 `self_improving_preflight` JSON 摘要，说明 HOT / WARM / COLD 加载策略和本次 must obey 项。
- `init-root`、新任务创建、`init-project-runtime-roots`、resume 和同一任务 preflight 必须确保 `TASK_CONTEXT_ROOT/shared-memory/` 存在；该目录只保存摘要、索引、manifest、links、hash 和 metadata。
- task-context 不读取、不复制、不写入 raw evidence；raw evidence 只能通过 `artifact_link` / `source_reference` 指向 `ARTIFACT_ROOT`。
- shared-memory 的默认文件包括 `index.jsonl`、`context-items.jsonl`、`agent-findings.jsonl`、`recall-requests.jsonl`、`compression-events.jsonl`、`dedupe-index.json`、`hot.md`、`warm.md` 和 `cold-manifest.json`。
- Closeout footer 必须包含任务编号、恢复输入、task_id、当前 run、状态、最近 checkpoint、当前系统时间、task-kb、下一步建议和 lease。
- 编号未分配时，closeout 必须说明 `task_context_status: not_allocated`、`blocked_reason` 和 `resume_command: unavailable because no 6-digit task number was created`，不得只省略 footer。
