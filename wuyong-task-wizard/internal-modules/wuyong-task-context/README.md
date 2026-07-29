# wuyong-task-context

`wuyong-task-context` 是 `wuyong-task-wizard` 在 Managed Workflow admission 后按需加载
的内部 project-local 单快照 provider。Wizard 是唯一公开任务执行入口；本 module 不创建
公开菜单或第二套 lifecycle。唯一公开的工程项目恢复 alias `wuyong-task-resume` 只读调用
canonical reader，并归一化回 Wizard。

当前版本：`0.17`。

## 当前默认合同

- Direct Execution 为零持久化：不加载本 module，不创建 `codex_context` /
  `codex_artifact`，不要求 task number 或 snapshot。
- Managed Workflow 先执行 `admission-before-artifact`；只有
  `contract-required|full-runtime`、`task_persistence_required=true` 且边界满足后，
  才创建 project-local snapshot。Direct/non-managed 与 `control-only` 是仅有的成功
  no-op；`blocked` 或 `route-not-ok` 必须失败且零写。route 名称本身不是写入授权。
- 写 snapshot 的唯一授权链从 `workflow_wizard_bridge admit-route` 的
  `wuyong-checkpoint-admission/v1` 开始。checkpoint context 四参数
  `route-packet/implementation-root/project-slug/task-id` 必须 all-or-none；v1 envelope
  以 domain-separated canonical JSON SHA-256 绑定 root、project/task、route、
  slice、intent 与嵌套 admission v2 decision。driver
  `wuyong-wizard-context-checkpoint/v3` 从 canonical state path、安全重读并验证的
  state/admission 自动物化 exact `wuyong-workflow-checkpoint-binding/v1`，绑定
  workflow/run/slice/status 与 admission digest；`--workflow-binding` 只允许作为可选
  exact 一致性审计输入，若提供则必须匹配派生结果，生产调用方无需手工构造。driver
  验证完整链后才调用 `authorize_managed_checkpoint(...)` 生成仅限进程内部使用的
  `ManagedCheckpointAuthorization`。
  receipt 不能从 CLI/JSON 传入或由普通调用方构造；低层直接 `save`、直接调用 snapshot engine，
  或缺少 receipt 的写请求一律 fail closed。receipt 绑定
  project/task/root/route/admission/workflow/run/slice/status/state digest，不可
  序列化/持久化；`save_snapshot` 必须复验 v4 managed snapshot 的全部绑定。
  Direct/control-only 路径不请求 receipt。
  receipt 只是 fail-closed API discipline / accidental-misuse guard，不是同进程
  tamper-resistant security capability；可执行任意同进程 Python introspection 或
  `object.__setattr__` 的代码属于信任边界内，可能绕过封装。
- checkpoint driver 的实际入口是
  `wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/wizard_context_checkpoint.py`。
  最小生产输入顺序固定为：先由 `workflow_wizard_bridge admit-route` 生成带
  `wuyong-checkpoint-admission/v1` 的 bound admission，再准备 canonical workflow
  state 的项目相对路径与本次读取 bytes 的 SHA-256，最后把 route、admission、state
  path/SHA-256 和完整 snapshot 交给 driver。`--workflow-binding` 仅是可选 exact
  审计输入；首次保存不传 CAS 条件，更新时必须同时传最近 `revision` 与完整 Markdown
  `digest`。
- 唯一 current snapshot 位于
  `<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md`。
- 首次保存用 exclusive create；更新用最近 `revision` + 完整 Markdown `digest` 做
  CAS，经完整验证、flush/fsync 后原子替换。每个 `snapshot/` 只保留这一份 current
  文件，不保留 backup/history。
- 新写入的 envelope 固定为 `wuyong-project-task-context/v4`。v3 仅保持
  resume/list/validate 兼容；要从 v3 继续写入，必须使用新的 bound v1 admission、由
  driver 自动物化的 workflow binding/v1 与 v3 receipt，并以旧 v3 revision + 完整
  Markdown digest 做 CAS，原子迁移为 v4。v3 不能通过旧 CLI 或无绑定 direct save
  改写。v4 没有向下改写路径；回滚运行代码时必须原样保留 v4 快照并恢复或继续部署兼容
  v4 读取的 Task Context 代码，禁止用旧 CLI、旧 schema 或覆盖写把 v4 降级为 v3。
- Managed snapshot 引用的 workflow state 固定在项目相对路径
  `codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`。
  每次 resume/list/validate 都重新打开该文件，要求大小不超过 16 MiB、regular file、
  非 symlink、inode revalidation 通过，并对重新读取的 bytes 重算 SHA-256。state
  顶层仍校验 `workflow_id`、`run_id`、`slice_id`，同时其 canonical path 与 bytes
  digest 被 v1 workflow binding、v1 admission、v4 snapshot 和 receipt 链绑定；跨
  project/task/route/slice/workflow/run/state 的替换或重放必须在写入前失败且零写。
- snapshot/state 的安全存储 adapter 在 POSIX 使用
  `dir_fd`、`O_NONBLOCK|O_NOFOLLOW`、directory `flock` 与 inode revalidation；在
  Windows 使用 verified-parent handle 相对打开、reparse point 拒绝、拒绝
  `FILE_SHARE_DELETE` 的祖先句柄、named mutex 和 handle-based atomic rename。
  两个平台都在读取前后复验 regular-file 类型、目录项/打开对象身份及
  size/mtime/ctime；不能复用先前 stat/hash，也不存在不安全 fallback。
- admission/binding digest 是无密钥 SHA-256，不是签名、HMAC、nonce 或 freshness
  token；不能认证可同时重写全部输入并重算 digest 的攻击者，也不承诺阻断同一 exact
  binding 内的旧 packet。当前 replay 边界由 canonical namespace、exact binding、
  secure revalidation、进程内 receipt 与 bound CAS 共同提供；外部真实性需要独立可信
  签名或 attestation。
- `codex_context` 只保存 bounded summary/control block 和 cleaned artifact links。
  raw evidence、transcript、trace、截图、完整 dump 与 secret 不得写入其中。
- checkpoint/resume 不拥有完成权；Verification Gate 仍是唯一 completion authority。
  snapshot 的 `status=completed|closed` 还要求双重 authority：snapshot 侧
  `validation.status=pass`、
  `validation.completion_decision=completed`、`validation.pending=[]`、`blockers=[]`
  且 acceptance matrix 全部为 `pass`；workflow state 侧同时为 `closed_done` / `done`。
  两侧受检映射不是字段直接等同，也不削弱 Verification Gate 的最终完成权。

旧的全局 6 位任务编号、task-record、resume-card、lease、shared memory 与 standalone
命令只保留为显式 legacy compatibility。

## 适用场景

- admitted Managed Workflow 需要跨边界 checkpoint、resume 或受控交接。
- 公开恢复 alias 需要在显式 project namespace 下只读 resume/list/validate；它不保存
  snapshot，也不取得写 authority。
- 恢复时需要校验唯一 current snapshot、project/task binding、CAS revision/digest 和
  workspace drift。
- 显式 legacy compatibility 需要查看旧全局任务索引、soft delete 或恢复旧任务。

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/self-test.sh
python3 scripts/run_task_context_selftest.py
```

Windows:

```powershell
py -3 scripts\run_task_context_selftest.py
```

## 关键边界

- `TASK_CONTEXT_ROOT` 保存 registry、resume index 和 redacted task summary。
- `list` 默认只显示未删除的 managed tasks；`list --status deleted` 查看已 soft delete 的任务。
- `preflight 123456 --action "restart autotest"` 用于同一任务语境下执行 shell / browser / tmux / 重启 / 测试命令前的硬检查；它会先做 minimal resume，并要求先输出 Task Context Status、Correction Memory Status、Habit Re-Entry Gate、Resume Execution Gate、Policy Decision Status 和 Progress Status，不能把命令降级成普通运维动作。长等待返回后若距离上一条用户可见进度已超过约 30 秒，必须先补 `long_wait_after_tool_return` 进度更新。
- `preflight` 返回 `self_improving_preflight`，默认只加载 HOT `memory.md`、匹配 project/domain 的 WARM 记忆、最近 high priority corrections 和 unresolved errors；`archive/` COLD 记忆默认不加载。
- `resume_load_plan` 明确 `forbidden_loads`，包括 raw evidence、terminal transcript、截图、trace、全量 task-kb、历史 runs、全部 skill 文档和 self-improving COLD archive。
- `delete 123456` 不物理删除目录，只把任务状态改为 `deleted` 并释放 active lease 索引；`restore 123456` 可恢复。恢复 active/running 任务时默认回到 `paused`。
- `TASK_CONTEXT_ROOT` 是全局轻量索引；未显式指定时默认使用跨账号共享的 `$HOME/.wuyong/task-context`，不随 `CODEX_HOME` 账号 profile 切换。新任务默认项目级 `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`，`ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`；`CONTEXT_ROOT` / `ARTIFACT_ROOT` 环境变量只作为 ignored diagnostics 显示，缺少 `IMPLEMENTATION_ROOT` 时必须 blocked，不能作为 wizard 持久化 fallback。`KNOWLEDGE_ROOT` 仍可保存到 `<TASK_CONTEXT_ROOT>/config/root-defaults.json`，供后续 wizard 新任务作为 proposal-first 知识库默认值。
- legacy 全局 `context_root` / `artifact_root` 只读显示为 `legacy_global_context_root` / `legacy_global_artifact_root`，新任务默认忽略，不能覆盖项目级 context/artifact root。
- 恢复默认只加载 task-record、resume-card、latest-run、lease 和 context-links；raw evidence、全量 task-kb、全部历史 run 和所有 skill 文档不进入 bootstrap。
- `show` 无任务编号时只读展示当前运行环境 ROOT 信息，包括解析后的 `TASK_CONTEXT_ROOT`、当前 `IMPLEMENTATION_ROOT` 来源、项目级 `CONTEXT_ROOT` / `ARTIFACT_ROOT` 默认值、全局 `KNOWLEDGE_ROOT` 默认值、root_sources、root_scopes 和存在性。
- `resolve-runtime-roots` 是 habit-lite/full standalone 和 wizard 都可复用的确定性 root helper；`--no-ensure-project-roots` 只解析不创建，`--ensure-project-roots` 才非破坏性创建项目级 `codex_context` / `codex_artifact` 和缺失的最小 README.md / AGENTS.md。helper 不分配任务编号、不写 raw evidence、不写 verified knowledge、不创建 `codex_knowledge`。
- `init-project-runtime-roots` 是 wizard Root Layout Decision Option 的确定性初始化命令，不是新的公开任务入口，也不是 task-wizard 主菜单项。它复用 runtime root 解析，在项目级 `codex_context` / `codex_artifact` 下创建 wizard-compatible registry、templates、indexes、project skeleton、task/run skeleton、runtime-output-sync 和空 artifact manifest；不分配 6 位任务编号、不覆盖已有 README.md / AGENTS.md、不写 raw evidence、不写 verified knowledge、不创建 `codex_knowledge`。
- `resume_load_plan` 必须明确 loaded_files、deferred_files、forbidden_loads、raw_evidence_loaded、task_kb_full_loaded 和 history_runs_loaded。
- `shared-memory/` 是多 Agent 共享上下文池，只保存摘要、索引、manifest、links 和 metadata；`dedupe_key` 相同的 context item 只保存一份并合并 `evidence_refs`。默认加载 `hot.md`，`warm.md` 由 context-budgeter 按 profile 决定，`cold-manifest.json` 默认只读索引。
- 未显式指定 `TASK_CONTEXT_ROOT` 时，macOS / Linux 默认 `$HOME/.wuyong/task-context`，Windows 默认 `$HOME\.wuyong\task-context`。`CODEX_HOME/wuyong-task-context` 是 legacy profile-local root，可通过 `import-root` 迁移；不要共享 `auth.json`。
- 显式指定 `TASK_CONTEXT_ROOT` 或 `WUYONG_TASK_CONTEXT_ROOT` 时，该路径默认是父目录，实际写入 `<指定目录>/wuyong-context-task/`；如果显式路径本身已经是 task context root 或已有 `registry/` / `tasks/`，才直接使用。
- `CONTEXT_ROOT` 保存 Markdown summary、handoff、evidence manifest 和 task-kb。
- `ARTIFACT_ROOT` 保存 raw evidence。
- `KNOWLEDGE_ROOT` 只接收 proposal，真实写入需要用户编号确认。
- 只有 admitted Managed Workflow 的持久化产出需要 runtime output record；Direct
  Execution 和 `control-only` 成功 no-op 不创建 runtime output artifact；blocked
  admission 或 `route-not-ok` 失败且同样保持零写。
  Managed 的 cleaned summary 写入项目级 `CONTEXT_ROOT`，raw artifact metadata 写入
  `ARTIFACT_ROOT`；可复用结论仍是 proposal-first。
- 存在敏感资料、secret 或未授权写入风险且未确认授权 root 时，只写 redacted stub 或阻塞。

## 管理命令

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py list
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py show
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py show 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py resolve-runtime-roots --implementation-root <path> --ensure-project-roots --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py resolve-runtime-roots --contract task-contract.json --no-ensure-project-roots --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <path> --project-slug <project_slug> --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <path> --project-slug <project_slug> --task-id task-123456 --run-id run-20260513-120000-jst --format json
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py preflight 123456 --action "restart autotest"
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py record-output 123456 --run-id <run_id> --title "test result" --summary "TACO cleaned summary" --compression-status compressed
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py delete 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py restore 123456
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py root-defaults
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py import-root --from <old-root> --to $HOME/.wuyong/task-context --pause-active --dry-run
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py import-root --from <old-root> --to $HOME/.wuyong/task-context --pause-active --confirm import
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py init --task-context-root <TASK_CONTEXT_ROOT>
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py add-item --task-context-root <TASK_CONTEXT_ROOT> --item-json '<json-or-file>'
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py build-hot --task-context-root <TASK_CONTEXT_ROOT>
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py build-cold-manifest --task-context-root <TASK_CONTEXT_ROOT>
```
