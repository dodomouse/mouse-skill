---
name: wuyong-task-context
description: Managed Workflow admission 后按需启用的内部 project-local 单快照 provider；旧六位任务索引仅保留显式 legacy compatibility。
---

# wuyong-task-context

`wuyong-task-context` 是 `wuyong-task-wizard` 的内部支撑 module。Wizard 是唯一公开
任务执行入口；本 module 不自行形成公开菜单或第二套 lifecycle。唯一公开的工程项目恢复
alias `wuyong-task-resume` 只调用本 module 的 canonical reader，并归一化回 Wizard。

## V0.17 Canonical Managed Snapshot Contract

- Direct Execution 固定为 `task_persistence_required=false`：不加载本 module、不分配任务号、
  不创建 `codex_context` / `codex_artifact`，也不因快照不存在而阻断最终回复。
- Managed Workflow 必须先执行 `admission-before-artifact`。只有 decision 为
  `contract-required|full-runtime`、`task_persistence_required=true` 且 Path/Policy
  边界可写时，才加载本 module 并创建首个快照。
- snapshot 写权限只来自 Wizard V9 route packet 与 Managed Workflow admission
  decision。`workflow_wizard_bridge admit-route` 仅在 `--route-packet`、
  `--implementation-root`、`--project-slug`、`--task-id` 四项同时提供时增加
  `wuyong-checkpoint-admission/v1`；该 envelope 以 domain-separated canonical JSON
  SHA-256 绑定 canonical implementation root、project/task、route packet/id、Slice
  Contract/id、intent 与嵌套 `workflow_admission_version=v2` decision。
- checkpoint driver `wuyong-wizard-context-checkpoint/v3` 从 canonical state path、
  安全重读并验证的 state 与 admission 自动物化 exact
  `wuyong-workflow-checkpoint-binding/v1`，绑定 workflow/run/slice/status 与 admission
  binding digest。`--workflow-binding` 只是可选 exact 一致性审计输入；提供时必须与
  driver 派生结果完全一致，生产调用方无需也不得被要求手工拼装 binding。driver 复算
  可验证 digest、校验 route/admission/workflow binding/state SHA-256 后，才调用
  `authorize_managed_checkpoint(...)` 生成 `ManagedCheckpointAuthorization`。
  receipt API 不接受 CLI/JSON 注入或普通调用方自造；低层 `save`、直接调用 snapshot engine，
  或只有 schema/CAS 正确但没有该内部回执的请求，都必须拒绝且零写。receipt 是不可
  序列化/持久化的进程内 API marker，绑定 project/task/root、route/admission、
  workflow/run/slice/status 与 state digest；`save_snapshot(...,
  authorization=receipt)` 还必须复验 v4 snapshot 的全部绑定。
  该对象只是 fail-closed API discipline / accidental-misuse guard，不是同进程防篡改的
  security capability；能够执行任意同进程 Python introspection 或
  `object.__setattr__` 的代码处于信任边界内，可能绕过对象封装；receipt 不提供对抗
  此类代码的安全隔离。
- Direct/non-managed 与 Managed `control-only` 是仅有的成功 no-op：保持零写。
  `blocked` 或 `route-not-ok` 是失败且必须零写，不能包装成成功 no-op。
  `large-playdown`、`takeover` 或其他 route 名称本身不构成持久化授权。
- 唯一当前快照路径固定为
  `<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md`。
  环境变量、`CODEX_HOME`、`$HOME` 与 legacy global root 不得改变该路径。
- `wuyong-task-resume` 只允许显式 project namespace 下的 `resume/list/validate`，
  不提供 `save`、不生成 receipt，也不取得写权限；省略 task id 时只允许 canonical
  reader 的唯一未完成任务选择规则。
- 首次保存必须 exclusive create；后续保存必须携带最近成功 save/resume 返回的
  `revision` 与完整 Markdown `digest` 做 CAS。候选经完整验证、flush/fsync 后原子替换，
  失败保留旧快照，成功后 `snapshot/` 只保留 `current-context.md`。
- 当前写入 schema 是 `wuyong-project-task-context/v4`。旧
  `wuyong-project-task-context/v3` 只允许 resume/list/validate；不能直接续写。迁移必须
  取得新的 v1 admission、由 driver 自动物化的 v1 workflow binding 与 v3 receipt，并对
  已读取 v3 的 `revision` + 完整 Markdown `digest` 做 bound CAS，成功结果始终写成 v4。
- 安全存储按平台选择等价的 fail-closed adapter：POSIX 使用 `dir_fd`、
  `O_NOFOLLOW|O_NONBLOCK`、directory `flock` 和 inode revalidation；Windows 使用
  verified-parent handle 相对打开、reparse point 拒绝、拒绝 `FILE_SHARE_DELETE`
  的祖先句柄、named mutex 与 handle-based atomic rename。任一平台缺少所需原语时均
  fail closed，不使用 check-then-open 或外部 fallback。
- snapshot 与 workflow state 的每次读取都从已验证父目录重新打开；读取前确认打开对象
  与目录项是同一 regular file，读取后再次比较身份及 size/mtime/ctime。Windows 额外
  拒绝 junction/symlink 等 reparse point；任何类型变化、替换或读中变化都 fail closed，
  不能复用旧 stat/hash。
- Managed snapshot 引用的 canonical workflow state 固定为项目相对路径
  `codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`。
  每次 resume/list/validate 都必须重新打开该文件，确认不超过 16 MiB、是 regular file、
  不是 symlink，完成 inode revalidation，并对本次重新读取的 bytes 重算 SHA-256。
- workflow state JSON 顶层身份保持 `workflow_id`、`run_id`、`slice_id`；完整持久化链
  还把 canonical state path/bytes digest 与 v1 workflow binding、v1 admission、v4
  snapshot envelope 和进程内 receipt 共同校验。因此把 state 或 receipt 跨
  project/task/route/slice/workflow/run namespace 重放，或替换 state bytes，必须在写入
  前失败且零持久化。
- 上述 digest 是无密钥 SHA-256 完整性绑定，不是数字签名、HMAC、nonce 或 freshness
  证明；它不能认证可同时改写全部输入并重算 digest 的攻击者，也不能单独阻止同一绑定
  内的旧 packet 重放。边界内的 replay 防护依赖 exact identity binding、canonical
  root/path、安全 descriptor revalidation、不可持久化 receipt 与 revision+digest CAS；
  需要对抗外部恶意重签发时必须另加可信签名/attestation。
- 完成态实行双重 authority 校验。snapshot 侧只有同时满足以下条件才可写
  `status=completed|closed`：
  `validation.status=pass`、`validation.completion_decision=completed`、
  `validation.pending=[]`、`blockers=[]`，且
  `validation.acceptance_matrix[*].status` 全部为 `pass`；workflow state 侧还必须同时为
  `status=closed_done`、`completion_decision=done`。任一侧不足都不得保存完成态。
- `current-context.md` 只保存 bounded Markdown summary、受限 machine-readable control
  block 与清理后的 artifact links。raw logs、terminal transcript、trace、截图、完整
  JSON dump、二进制和 secret 不得进入 Markdown-only context。
- snapshot、checkpoint、resume、cache 与 worker result 仅是恢复/证据输入；最终完成状态
  始终由 Verification Gate 决定。上述双重 authority 是必要的一致性证明，不建立旁路
  completion authority；workflow runtime 的 `status=closed_done` /
  `completion_decision=done` 只能在 snapshot Gate 同时通过后映射为
  `status=completed|closed` / `validation.completion_decision=completed`。

旧的 `TASK_CONTEXT_ROOT`、六位 task number、lease、resume-card、shared memory 和
standalone 管理命令只保留为显式 legacy compatibility，不参与新 Managed Workflow
默认 source of truth。相关命令不进入 Wizard 菜单：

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

- Wizard 已把任务判定为 Managed Workflow，admission 返回
  `contract-required|full-runtime`，且需要 project-local checkpoint/resume。
- 已启用的 Managed 任务在 decision、assumption、授权、文件写入批次、验证/评审/agent
  结果、phase/blocker/next action、handoff、PreCompact 或最终回复边界更新唯一快照。
- 需要安全读取并校验唯一 current snapshot、检查 workspace drift，再恢复同一 Wizard
  生命周期。
- 用户显式请求 legacy compatibility 时，才使用以下六位任务索引、lease 与 standalone
  协议。
- 另一个 Codex 输入 `$wuyong-task-wizard <6位编号>`，需要先通过 `wuyong-context-budgeter` 生成 minimal bootstrap 计划，读取 task-record、resume-card、latest-run、lease 和 context links，直接返回 roots、effective_config 和 resume_load_plan，再按需延迟读取 handoff、run summary、closeout、evidence manifest、artifact links 和 task-kb 条目。
- wuyong-task-wizard 触发 Session Renewal Gate，需要内部写入 `session-renewal-handoff.md`、刷新 resume-card/latest-run、记录 lease transition，并生成最短恢复命令。用户只需要在新会话输入 `使用 $wuyong-task-wizard <task_no>`。
- wuyong-task-wizard 需要在启动和 checkpoint 后连续读取后续任务时，task-context 支持在 `TASK_CONTEXT_ROOT/queue/task-queue.json` 保存无编号 inbox 队列，也支持在 `TASK_CONTEXT_ROOT/tasks/<task_no>/queue/task-queue.json` 保存任务内本地文件队列。队列是下一阶段输入，不是 completed / PASS / verified 证据。
- 需要检查 active / stale lease，避免并发写入。
- 用户只想查看当前运行环境 ROOT、被管理任务、软删除任务或恢复被 soft delete 的任务，不需要进入完整 wizard。

## 核心约束

- 新 Managed Workflow source of truth 是 project-local
  `snapshot/current-context.md`；下面的六位编号、global root 和 resume-card 约束均属于
  显式 legacy compatibility。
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
- 已启用持久化的 Managed Workflow 产出通过 `record-output` 或等价动作生成 runtime sync 判定：raw evidence / full output 进入项目级 ARTIFACT_ROOT，cleaned summary、ledger、manifest 和 links 进入 CONTEXT_ROOT。普通 Direct Execution 不调用 `record-output`，不要求 runtime sync artifact。
- `record-output` 只接受 TACO-inspired cleaning 后的 summary 和 compression status；不得用它写 raw body、secret、cookie、token、password、private key 或 terminal transcript 原文。
- RTK-inspired gain / rewrite / wrapper 能力是 Task Context 的内部输出同步辅助，不新增公开入口。gain 统计只读本地 event metadata，不联网、不 telemetry；rewrite planner 只能 suggest，不自动执行；`scripts/wuyong_observe.py` wrapper 只能显式调用，并且必须受 Policy Decision、Resume Gate、allowed_paths / no_touch_paths 和 root 授权约束。
- 不吸收 RTK hook install、telemetry、auto rewrite default 或 Rust CLI 产品形态；错误保真、exit code、stderr/stdout 语义和 full-output recovery 优先于 token saving。
- `task-kb` 位于 `CONTEXT_ROOT/<project_slug>/tasks/task-123456/task-kb/`，不是长期知识库。
- 长期知识默认先生成 `CONTEXT_ROOT` proposal artifact；`KNOWLEDGE_ROOT` 默认只接收 proposal index / metadata，真实写入和 verified 晋升前必须通过编号确认与既有 README / AGENTS 治理。
- 启用持久化时，项目级 `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`、`ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`，policy marker 为 `project-local-only-no-context-artifact-fallback`。环境变量、显式外部 root 和 legacy global root 只作 ignored diagnostics。普通 `$wuyong-task-wizard` Direct Execution 不创建或更新这些目录。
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
- 只有 task-context 已激活时，Task Wizard Output 才包含 `Task Context Status`；Direct Execution 标记内部 `not-required` 即可，无需展示。
- 同一任务命令 preflight 必须包含 `Self-Improving Preflight` 或等价 `self_improving_preflight` JSON 摘要，说明 HOT / WARM / COLD 加载策略和本次 must obey 项。
- `init-root`、新任务创建、`init-project-runtime-roots`、resume 和同一任务 preflight 必须确保 `TASK_CONTEXT_ROOT/shared-memory/` 存在；该目录只保存摘要、索引、manifest、links、hash 和 metadata。
- task-context 不读取、不复制、不写入 raw evidence；raw evidence 只能通过 `artifact_link` / `source_reference` 指向 `ARTIFACT_ROOT`。
- shared-memory 的默认文件包括 `index.jsonl`、`context-items.jsonl`、`agent-findings.jsonl`、`recall-requests.jsonl`、`compression-events.jsonl`、`dedupe-index.json`、`hot.md`、`warm.md` 和 `cold-manifest.json`。
- 已分配任务编号的持久化任务，Closeout footer 包含任务编号、恢复输入、task_id、当前 run、状态、最近 checkpoint、task-kb、下一步建议和 lease。
- Direct Execution 未分配编号是正常 `not-required`，不需要 footer、blocked reason 或 unavailable resume command。
