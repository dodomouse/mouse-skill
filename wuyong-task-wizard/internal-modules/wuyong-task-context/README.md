# wuyong-task-context

`wuyong-task-context` 是 `wuyong-task-wizard` 的内部任务上下文管理器。它维护全局 6 位任务编号、task-record、run-record、resume-card、task-kb、lease 和恢复索引，也提供 `resolve-runtime-roots` / `init-project-runtime-roots` / `list` / `show` / `delete` / `restore` 这组轻量 standalone 管理命令。它还把默认 self-improving memory root 固定为 `TASK_CONTEXT_ROOT/self-improving/`，供 `wuyong-correction-memory` 记录和召回。

## 适用场景

- 新任务在 wizard 中确认了路径、安全边界和验收条件后，需要创建任务编号。
- 阶段 closeout 或最终 closeout 需要打印恢复命令。
- 新 Codex 通过 `使用 $wuyong-task-wizard 123456` 先由 `wuyong-context-budgeter` 执行 minimal bootstrap，拿到 roots、effective_config 和 resume_load_plan 后再按需读取上下文并继续。
- 需要避免多个 Codex 对同一任务并发写入。
- 需要直接查看被管理任务、soft delete 某个任务或恢复已删除任务。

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
- 每一次任务产出都要有 runtime output record：TACO cleaned summary 写入项目级 `CONTEXT_ROOT` 的 `runtime-output-ledger.md` / run `runtime-output-sync.md`，raw artifact metadata 写入项目级 `ARTIFACT_ROOT` 的 `artifact-manifest.json`，可复用结论仅在治理允许时写入全局 `KNOWLEDGE_ROOT` proposal-only 记录，否则写 blocked reason。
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
