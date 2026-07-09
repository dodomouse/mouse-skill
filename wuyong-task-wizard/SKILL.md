---
name: wuyong-task-wizard
description: 唯一公开任务入口：无菜单接收任务指令或用 6 位任务编号恢复，先做完整指令分析，再由 workflow runtime 控制 slice-first、playdown、habit 并发和 verification gate。
---

# wuyong-task-wizard

`wuyong-task-wizard` 是 Wuyong Skill Cluster 的唯一公开任务入口。它不再显示固定主菜单；每次启动先完整分析用户指令，再拆分为 route template、parallel work units 和 serial playdown tasks。全任务由 `wuyong-workflow-runtime` 进行全局控制；执行纪律内置 canonical `wuyong-habit`，并使用 superpowers 与 playdown 约束任务拆解、并发和验证。

## 优先入口

- Slice Contract：`wuyong-slice-contract`
- 路由矩阵：`references/routing-matrix.md`
- 输出模板：`templates/task-wizard-output-template.md`
- Prompt pack：`prompt-packs/task-wizard.md`
- 承接协议：`references/takeover-protocol.md`
- 平台支持：`references/platform-support.md`
- Root storage layout：`references/root-storage-layout.md`
- 内部 skill 覆盖：`references/internal-skill-coverage.md`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 公开入口原则

- 全局唯一用户入口：`$wuyong-task-wizard`。
- 用户不需要记忆内部 skill 名称。
- 所有用户可见输出默认使用简体中文。
- public menu removed：`public_menu_count: 0`，不显示固定 1-6 选择。
- Legacy audit compatibility labels only, not menu items: `6. 承接已有 Codex / 无上下文任务`。
- 空白启动时询问任务描述或缺失边界，不输出菜单。
- route 由 Instruction Analysis 选择：healthcheck、bugfix、code-analysis、small-task、large-playdown、takeover 只是内部 route templates，不是用户菜单。
- ultra / workflow 只能作为 execution_intensity / runtime control，不是公开菜单项。
- scaffold / commit / push / PR / publish 是 explicit optional gate 或 lifecycle action，不是默认主菜单项。
- 提交、push、发布、知识库写入只由显式用户指令触发 publish gate；不会自动 commit、push 或 force push。
- wizard activation 默认进入指令分析；只有可运行 Slice Contract 存在且 execution gate 允许时，才由内置 `wuyong-habit` materialize work units 并请求真实 subagent delegation。
- 使用 wizard 时必须在当前任务合约中记录：`superpowers`、`wuyong-workflow-runtime`、`wuyong-task-playdown`、`wuyong-habit` 和 `wuyong-slice-contract` 的 required / built-in 状态。
- 默认 Workflow Runtime / Playdown Decomposition Gate：每次 `$wuyong-task-wizard` 指令分析后，都必须先由 `wuyong-workflow-runtime` 作为全局控制层、`wuyong-task-playdown` 作为 slice/playdown 拆分层，拆出 `parallel_work_units`、`serial_playdown_tasks` 和 blocked items；不得绕过 workflow/playdown 直接进入单 agent 执行。
- 默认并发判定：wizard 必须在当前 active slice 内判断哪些 work units 互不依赖、无路径冲突、可独立验收，并把这些 work units 交给 canonical `wuyong-habit` 生成 adaptive concurrency plan；只要 host delegation 可用且存在 2 个及以上 ready independent work units，就必须请求真实多 agent delegation。
- 能并发的任务必须优先并发执行；串行只允许用于 dependency、path conflict、critical section、policy 或 verification bottleneck，并必须写 Downshift Record。

### Default Workflow Runtime / Playdown Decomposition Gate

`$wuyong-task-wizard` 默认必须通过 `wuyong-workflow-runtime` 和 `wuyong-task-playdown` 完成任务拆分与并发判定：先由 workflow runtime 建立全局 route / work unit / wave 控制，再由 playdown 区分 active slice 内的 `parallel_work_units` 与 `serial_playdown_tasks`。wizard 不得绕过该 gate 直接进入单 agent 执行。

该 gate 的输出必须交给 canonical `wuyong-habit` 做 adaptive concurrency planning。若 host 支持真实 delegation 且当前 active slice 有 2 个及以上 ready independent work units，wizard 必须请求真实多 agents；若不能 spawn、只能单 agent、或需要降级，必须输出 Downshift Record，说明 host capability、依赖、冲突、容量、临界区、验证瓶颈、contract violation 或 ready work units 不足。

显式 optional gate：

- Agent-friendly scaffold：只有用户明确请求创建 agent-friendly 新项目、scaffold project 或初始化项目骨架时触发；默认 plan-only。scaffold 前必须确认 target directory、写入授权、allowed_files / allowed_writes、no_touch、file list、max_change_budget 和 validation command；不自动 git init、不自动 commit / push、不创建 PR。
- Publish / commit / push / PR：只有用户明确请求 git commit、git push、提交并 push、创建 PR 或 publish package 时触发；不由菜单项隐式授权。push 必须 separate confirmation，force push 永远禁止，并必须通过 Publish Package Gate、Verification Gate、Human Ownership Gate、Change Impact Review、no raw artifact 和 no unauthorized knowledge write。提交代码默认排除 `codex_context/` 和 `codex_artifact/`；只有明确授权提交 context/artifact，才可把这两个运行态目录中已审查且在 allowed paths 内的文件纳入提交包。

## Slice-First 核心协议

每个 wizard 分支必须先落到 Slice Contract。字段以 `wuyong-slice-contract` 为准：

- `slice_id`
- `slice_type`
- `primary_goal`
- `primary_output`
- `allowed_reads`
- `allowed_writes`
- `allowed_files`
- `no_touch`
- `max_change_budget`
- `verification_command`
- `done_when`
- `stop_when`
- `evidence_required`
- `continuation_policy`
- `status`

状态只允许：

- `pending`
- `running`
- `done`
- `partial`
- `blocked`
- `unverified`
- `out_of_scope`

推进规则：

- 模糊任务必须先生成 Slice Contract，不直接执行。
- 一个请求包含多个目标时，必须拆成多个 slices，不能塞进一个 slice。
- 只有 `done` 可以进入下一个 slice；只有当前 slice 状态为 done，才能进入后续 slice。
- 每次 slice 开始执行或完成收口时，必须输出 `Slice Progress Ledger`：完整 `slices` 列表、当前 slice 序号 / 总数、当前 `slice_id`、生命周期事件、状态、上一 / 下一 slice 和是否允许推进。
- `partial`、`blocked`、`unverified`、`out_of_scope` 都必须停止 pipeline。
- 没有 `verification_command` 且没有等价验收标准时，最终状态最多只能是 `unverified`。
- 没有 verification_command 的 slice 不能声明 `done`。
- 发现改动超过 `max_change_budget` 时，状态必须是 `out_of_scope`，并建议拆新 slice。
- 需要产品 / 业务判断时，状态必须是 `blocked`，不能由 AI 自行决定。
- 没有 `allowed_files` / `allowed_reads` 不执行写操作。

### Slice Progress Ledger

wizard 在以下事件必须打印完整 slice 进度，而不是只打印当前 slice：

- `slice_start`：进入每个 slice 执行前。
- `slice_complete`：每个 slice 的 Verification Gate / Result Status 收口后。
- `resume` / `checkpoint`：恢复或检查点需要重建当前 active slice 时。

`Slice Progress Ledger` 必须包含：

- `lifecycle_event`: `slice_start` / `slice_complete` / `resume` / `checkpoint`
- `pipeline_id`
- `current_slice_index`
- `total_slice_count`
- `current_slice_id`
- `current_slice_summary`
- `previous_slice_id`
- `next_slice_id`
- `may_advance_to_next_slice`
- `slices`: 完整列表；每个 slice 至少列 `slice_id`、`slice_type`、`primary_goal`、`primary_output`、`status`、`verification_command` 或等价验收摘要、`auto_continue_allowed`

输出可压缩为紧凑表格或 YAML 列表，但不能省略完整 slice 列表；即使只有一个 slice，也必须显示单项列表和 `current_slice_index=1` / `total_slice_count=1`。`slice_complete` 时必须同时显示完成后的状态、是否允许进入下一 slice，以及下一步动作。

默认 Complexity Budget：

- `primary_goal` 最多 1 个。
- `primary_output` 最多 1 个。
- 默认 `max_modified_files=3`。
- 默认不改依赖、数据库、全局配置、锁文件。
- 默认不跨多个业务模块。
- 默认不同时做分析、设计、开发、测试、文档和知识库写入。

## 默认输出结构

wizard 默认输出必须简化为：

- Instruction Analysis
- Task Decomposition
- Workflow Runtime Control
- Current Understanding
- Slice Contract
- Parallel Work Units
- Serial Playdown Tasks
- Playdown Pipeline，仅大任务需要或存在串行依赖时需要
- Slice Progress Ledger，每次 slice 开始、完成、resume 或 checkpoint 时必须输出
- Execution Gate
- Agent Pool Continuity Gate
- Continuous Refill Status
- Verification Gate
- Result Status
- Next Action
- 当前系统时间

以下状态块只按需紧凑输出，不作为启动默认大块：

- Active Route Skills：必须至少记录 `superpowers`、`wuyong-workflow-runtime`、`wuyong-task-playdown`、`wuyong-habit`、`wuyong-slice-contract`
- Runtime Execution Layer：仅当 `task_type == execution`、显式 runtime execution intent，或 workflow-runtime 已物化可执行 `work_unit` 时输出；默认 `disabled`。
- Test Co-change Gate：仅当写代码、补测试、修 bug、formal vertical-slice / test-complement 或 publish package 检查涉及行为代码时输出；默认不展开。
- `wuyong-context-budgeter`
- `wuyong-correction-memory`
- `conditional-pending`
- Habit Mode Status
- Runtime Trace
- Policy Decision
- Closeout Sync
- Token / Context Savings Metrics
- Diagram Artifact

## 指令分析与任务拆分

每次 wizard 执行前必须先完成 Instruction Analysis，不得直接按菜单号或旧分支文案执行。

Instruction Analysis 必须输出：

- 原始用户指令的完整摘要。
- route template 推断：`healthcheck`、`bugfix`、`code-analysis`、`small-task`、`large-playdown`、`takeover` 或 explicit optional gate。
- 写入 / 只读 / resume / publish / sensitive / browser / network / git / knowledge 等风险标签。
- required skills：`superpowers`、`wuyong-workflow-runtime`、`wuyong-task-playdown`、`wuyong-habit`、`wuyong-slice-contract`。
- 当 Instruction Analysis 判定 `task_type == execution` 时，optional route skill 可以加入 `wuyong-runtime-execution`；它不是 public menu item，只能执行 workflow-runtime 已物化的 `work_unit`。
- 当写入 slice 或 publish package 涉及行为代码改动时，optional route skill 可以加入 `wuyong-optimize-test`；它是 Test Co-change Gate，不是 public menu item。
- Policy Decision 前置状态。

Task Decomposition 必须先区分：

- `parallel_work_units`：互不依赖、无路径冲突、可独立验收、可交给真实 subagent 的 work units。
- `serial_playdown_tasks`：存在依赖、共享写入、临界区、顺序验证或用户确认要求的 tasks。
- `blocked_or_needs_user_decision`：缺少路径、边界、授权、验收或业务判断时的阻断项。

默认拆解控制：

- 每个 wizard 任务默认启用 `wuyong-workflow-runtime` + `wuyong-task-playdown` 进行任务拆分和 active-slice 并发判定，即使最终任务很小也必须记录 required / built-in 状态和拆解结论。
- `wuyong-workflow-runtime` 负责 workflow route control、work unit / wave / synthesis / verification handoff；`wuyong-task-playdown` 负责 slice-first pipeline、serial playdown tasks 和 active-slice 边界。
- 拆解后必须把 ready independent work units 交给 `wuyong-habit` 做 adaptive concurrency planning；若满足并发条件和 host capability，wizard 必须启动真实多 agents 或输出 Downshift Record。
- 只有 `plan-only`、clarification、blank startup、缺少 runnable Slice Contract、缺少授权边界、host capability 不可用、依赖 / 路径冲突 / 临界区 / 验证瓶颈等原因，才允许不启动多 agents；原因必须写入 `downshift_reasons` 或等价 gate 字段。

并发优先规则：

- 只要存在 2 个及以上 ready independent work units，wizard 必须通过内置 `wuyong-habit` 生成 adaptive concurrency plan，并请求 `wuyong-runtime-foundation.spawn-driver` 或 host-mediated route 创建真实 delegation。
- 不能因为第一个子任务完成就退化为单 agent。agent 退出、cleanup、critical section 退出、resume 或 checkpoint 后，必须重新执行 Agent Pool Continuity Gate。
- 若 active agent 数低于 effective target 且仍有 ready work units，必须输出 `continuous_refill.status=refill_required|refill_ready` 并继续 refill。
- 若无法 refill，必须输出 Downshift Record；原因只能是 host capability、policy、dependency、conflict、capacity、critical section、verification bottleneck 或 contract violation。
- 同会话 role-play、清单、persona review 或没有 `runtime_agent_id` / `spawn_call_id` 的摘要不能算真实 subagent evidence。

Healthcheck compact markers:

- Healthcheck Result Matrix
- 请选择健康检查范围
- `wuyong-task-context`
- final_healthcheck_decision

## Context Intelligence Preflight

wizard 的新任务启动、6 位任务编号 resume、同一任务 preflight 和 playdown/full execution 启动前，必须执行内部 Context Intelligence Preflight；这不是新菜单项，也不要求用户记忆新命令。

- 新任务启动时，先确保 `TASK_CONTEXT_ROOT/shared-memory/` 已初始化，再输出 `Context Intelligence Preflight`：`shared_memory_exists`、`hot_loaded`、`warm_loaded`、`cold_index_only`、当前 `profile`、`forbidden_summary_items`、`recall_required_before_final` 和未满足的 recall request。
- resume 已有任务时，默认只加载 `shared-memory/hot.md`、task-record、resume-card、latest-run、lease 和 context-links；`warm.md` 只按 profile 命中加载，`cold-manifest.json` 只读索引，不自动加载 raw evidence。
- 同一任务 preflight 时，根据用户动作选择 profile：修 bug / code review 使用 `codereview`，分析代码使用 `code-map`，知识库使用 `knowledge-build`，project-specific 使用 `project-ref-analysis` 或项目侧 profile registry，虚构 / 小说写作不再选择内部 profile，必须由 writing route 标记为外部 Fiction Engine 或 blocked / needs_user_decision；其他使用 `default`。
- 命令输出、搜索结果和子 Agent 报告默认走 `scripts/context_observation_compressor.py` 或等价 observation intake：先分类、判风险、低风险压缩、高风险索引，并保留 `artifact_link` / `source_reference`。
- 高风险内容不能被普通摘要替代；最终输出前若存在 high / critical claim，必须由 `wuyong-evidence-guardian` 执行 Evidence Compression Gate。
- closeout 阶段必须输出 Context Intelligence Closeout，汇总压缩事件、shared-memory、recall、evidence gate 和 correction proposal。

## Project Context Root Contract

使用 `$wuyong-task-wizard` 启动新任务、恢复 6 位任务、执行同一任务 preflight、playdown/full execution、checkpoint 或 closeout 时，任务正文上下文必须写入当前工程的项目级 context root：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

强规则：

- 当前工程由显式 `IMPLEMENTATION_ROOT`、当前工作目录和项目治理文件（`README.md` / `AGENTS.md` / `.git` 等）确定；若无法确定，wizard 必须先询问或返回 `blocked` / `needs_user_decision`，不得猜测写入位置。
- `TASK_CONTEXT_ROOT` 是全局轻量索引，只保存任务编号、resume 摘要、path links、lease、shared-memory 摘要和 redacted metadata；它不是任务正文上下文主体。
- 使用 wizard 启动、resume、preflight、checkpoint、playdown/full execution 或 closeout 时，必须创建或更新当前工程 `codex_context` 和 `codex_artifact`，并至少写入 `wizard_activation_status` / runtime-output-sync / artifact manifest 状态；无法写入时该 wizard 段必须 `blocked`，不得静默只读继续。
- wizard 的 handoff、run summary、task-kb、compressed observation、runtime-output-ledger、evidence manifest、artifact links、closeout sync report、docs / knowledge proposal 必须写入 `<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/` 或该任务的 run 子目录。
- `CONTEXT_ROOT` / `ARTIFACT_ROOT` 环境变量、legacy global `context_root` / `artifact_root`、`CODEX_HOME`、`TASK_CONTEXT_ROOT` 或显式外部 context/artifact root 都不能把 wizard 写入目标带离当前工程；runtime root policy marker 必须是 `project-local-only-no-context-artifact-fallback`，若缺少 `IMPLEMENTATION_ROOT` 或解析结果不是当前工程 `<IMPLEMENTATION_ROOT>/codex_context` / `<IMPLEMENTATION_ROOT>/codex_artifact`，wizard 必须阻塞写入并输出 planned path 与 blocked reason。
- 当前工程 `codex_context` / `codex_artifact` 尚未初始化或缺少运行状态文件时，必须使用 `python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <IMPLEMENTATION_ROOT> --project-slug <project_slug> --format json` 或带 `--task-id` / `--run-id` 的等价命令非破坏性创建或更新。
- 未能确定当前工程或项目 root 写入失败时，只能输出 planned paths、`runtime_output_sync_status: blocked` 和最小用户决策；不得静默改写到全局 root、环境变量 root、显式外部 root 或当前对话外的其他目录。
- raw evidence、raw logs、trace、terminal transcript、screenshot、video、large JSON 和二进制产物必须写入 `<IMPLEMENTATION_ROOT>/codex_artifact`；`codex_context` 只保存 Markdown 摘要、manifest、ledger 和 artifact links。

### Final Output Persistence Gate

wizard 在最终回复前必须执行 `Final Output Persistence Gate`，把用户可见最终产物与项目级运行记录绑定起来；这不是可选文档整理，也不能被“外部文件已经生成”替代。

触发条件：本阶段生成或更新任何最终交付物、桌面 / 下载 / 临时目录文件、报告、方案文档、图、导出包、扫描结果、代码地图、测试报告、浏览器下载或其他 user-visible artifact。

强规则：

- 最终交付物产生时必须实时登记到当前工程 `codex_context` / `codex_artifact`，不能等到 final 后补记；每个 checkpoint 和 closeout 都要复核登记状态。
- `required_context_files`: `02-run-summary.md` 或 run `run-summary.md`、run `resume-packet.md`、`artifact-links.md`、`evidence-manifest.md`、`runtime-output-ledger.md` 或 `runtime-output-ledger.jsonl`、run `runtime-output-sync.md`、`closeout-sync-report.md`。
- `required_artifact_files`: 最终交付物副本或可审计 artifact link、可读 `artifact-manifest.json` 或 Markdown manifest、必要时的 sha256 / size / source path / collected_at / related context link。
- `final_output_artifact_copies`: 必须列出已复制或登记到 `ARTIFACT_ROOT/<project_slug>/<task_id>/<run_id>/` 的最终交付物路径；若最终交付物只能留在外部路径，必须在 artifact manifest 和 `artifact-links.md` 中登记外部路径、hash、读取状态和 blocked / accepted reason。
- 没有 6 位任务编号不豁免项目级 task_id/run_id 持久化；未分配全局任务编号时仍必须使用当前 slice / task 的 `task_id` 和 `run_id` 写入项目级 context/artifact，并在 footer 说明 `task_context_status: not_allocated`。
- 如果任一 required context/artifact 记录缺失、manifest 不可读、最终交付物未复制且未登记、或 runtime-output-sync 未更新，`closeout_sync_gate_status` 必须是 `blocked` 或 `partial`，`final_response_allowed: false`，当前 slice 不能声明 `done`。
- final 回复必须列出项目级保存路径、最终交付物 artifact 副本 / link、hash 或验证结果，以及缺失项；不得只报告外部交付文件存在。

## 内部 Route Templates

以下只是 Instruction Analysis 的内部 route templates，不是用户菜单：

- `healthcheck`：生成 `healthcheck` slice；没有实际命令证据不得写 PASS。
- `bugfix`：生成 `bugfix` slice；必须有 failure signal、最小修复范围、回归测试映射和验证命令。
- `code-analysis`：生成 read-only analysis slice；默认不写文件。
- `small-task`：生成 single vertical slice；写前必须有 allowed files、Test Co-change Gate 判定和 verification。
- `large-playdown`：先生成 plan-only Playdown Pipeline；当前 active slice 内尽量并发，跨 slice 仍按 done gate 串行推进。
- `takeover`：先冻结现场并只读重建事实；不得自动继续执行。

明确绘图意图可以进入 diagram secondary route，例如流程图、架构图、技术图、状态机图、时序图、网络拓扑、数据流图、依赖图、可编辑 SVG 或修改已有图形。该能力仍通过 `$wuyong-task-wizard` 的指令分析进入，不增加菜单项，不要求用户记忆内部模块名，并按需 lazy load。

### Test Co-change optional gate

- `wuyong-optimize-test` 是测试共变更 Gate，可显式调用，也可由 wizard 在 `bugfix`、`small-task`、formal `vertical-slice` / `test-complement` 和 publish package 检查中按需挂载。
- `large-playdown` 的 plan-only 阶段只记录 `conditional-pending`；进入正式写入 slice 后才要求测试共变更检查。
- 目标工程测试根为 `<IMPLEMENTATION_ROOT>/test`。已有 `test/` 时复用；不存在时可在当前 `IMPLEMENTATION_ROOT` 内非破坏性创建 `test/README.md`、`test/test-manifest.json` 和标准子目录。
- 行为代码改动必须映射到新增 / 更新测试、manifest 记录、真实验证命令和 evidence；用户明确 waiver 时记录 `waived_by_user`，不得声称 fully verified。
- bugfix 必须优先有 regression case；security / auth / parser / migration 等敏感改动应优先包含 negative case。

### Writing optional route

- 写作请求仍必须落到某个内部 route template 或 explicit optional gate，不新增公开菜单项。
- 事实类写作、技术文章、方案文章、SEO 文章、基于来源证据的非虚构稿件，默认只路由到 `writer-system` Factual Writing Engine。
- `wuyong-technical-writer` 只保留为 legacy alias：检测到旧入口措辞时，提示事实类写作已迁移到 `writer-system` / `Factual Writing Engine`，并转换为 writer-system request；它不是 discoverable skill，旧 adapter 不得加载、不得恢复目录、不得作为 fallback 执行。
- 小说、长篇连载、虚构剧情、人物、世界观、章节续写和文学叙事不再由本仓库 repo-managed skill 承接；如需要执行，必须先转为外部 Fiction Engine 请求或明确标记为 blocked / needs_user_decision。
- 混合类写作必须先分类：`factual_claim_heavy` 走 Factual Writing Engine；`fiction_heavy` 走外部 fiction route 或 blocked；`mixed` 必须先询问边界或拆分为事实写作 slice 与虚构写作 slice，不能合并到一个写作路由执行。

### V8.0 Runtime Foundation

- `wuyong-runtime-foundation` 是 wizard 的 internal / optional foundation，不是 public menu item。
- wizard 在需要 run/slice 状态机、resume、agent evidence、worktree scan、cache lookup、primitive plan、readonly ref analysis 或 project-local foundation init 时按需 lazy-load。
- `selected_menu_branch` 在新合约中为 `not_applicable_menu_removed`；使用 `selected_route_source=instruction-analysis` 和 `route_template`。
- active route skills 可以包含 `wuyong-runtime-foundation`，但只有实际使用并有 evidence 时才能标记 used。
- wizard blank startup、clarification、plan-only 不初始化 runtime foundation，不 spawn agents。
- root layout：
  - `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/`
  - `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/`
- 不存在 project-local runtime foundation 时：
  - read-only route 可以输出 `planning_required` / `init_required`。
  - 用户明确授权初始化时，调用 `wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/init_project_runtime.py`。
  - 未授权写 `codex_context` 时，不得假装 runtime 可用。
- commit / branch / ref range / branch matrix analysis 可以使用 worktree adapter 的 read-only mode。
- 写任务使用 worktree candidate mode 必须另行通过 allowed_files、no_touch、Policy Decision、Verification Gate。
- `wuyong-workflow-runtime` 是 executable wizard route 的 required global controller；它也通过 `wuyong-runtime-foundation` 工作。
- `wuyong-runtime-execution` 是 workflow-runtime after_decompose 的 execution adapter skill，只在需要真实系统执行时按需启用，不替代 foundation、workflow、habit 或 playdown。

### Workflow Runtime Control

- `wuyong-workflow-runtime` 是 required_route_skill，不是 public menu item。
- 它在每个可执行 wizard 任务中负责全局 Workflow Runtime Contract、work units、waves、synthesis 和 verification handoff。
- 当 `task_type == execution` 或 explicit runtime execution intent 成立时，wizard route packet 必须把已物化 work units 标记为可进入 `wuyong-runtime-execution`；实际执行必须经 `aiskill.runtime_bridge.execute(work_unit)` 并返回 `state_change`、`observation` 和 artifact evidence。
- `wuyong-runtime-execution` 只执行 workflow-runtime 输出的 `work_unit`，不规划、不调度、不新增 loop、不新增 public menu；完成声明仍必须由 independent verifier / Verification Gate 决定。
- 对应场景主要是：
  - `code-analysis`：全仓 code-map、接口 / 数据流全局分析、多模块独立审计。
  - `large-playdown`：当前 active slice 已经被拆出，需要按 work units / waves 控制并发与串行。
  - `takeover`：只读接管和事实重建阶段可以使用 workflow runtime 做多源核验，但不得自动继续写代码。
  - `bugfix` / `small-task`：当任务可拆成多个独立分析、实现、验证、审计 work units 时，仍由 workflow runtime 控制并发与 refill。
- Playdown 仍然 `active_slice_limit: 1`，不允许不同 slices 无序并发。
- `route_modifier` 可以写 `workflow-runtime` 或 `ultra-workflow`，但 route 来源必须是 Instruction Analysis，不再是 menu selection。
- `required_route_skills` 必须包含 `wuyong-workflow-runtime`、`wuyong-task-playdown`、`wuyong-habit`、`superpowers` 和 `wuyong-slice-contract`。
- 当前工程 foundation code root 固定为 `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/`。
- raw workflow artifacts 固定为 `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/`。
- 不存在 foundation code root 时：如果用户已授权初始化，则创建；如果未授权写入 `codex_context`，则输出 `planning_required` / `blocked`，不得假装 runner 存在。
- 没有真实 delegation evidence 时，不得声称 workflow 已执行。
- 没有 runtime execution result、system state change、observation artifact 和独立 verifier evidence 时，不得声称 execution route 已完成。
- `host-mediated` 模式下，foundation spawn driver 只生成 prompt packets 和维护 state；真实 subagent delegation 必须由当前 Codex host 执行并产生 agent evidence。
- v0.3 workflow route 使用 `wuyong-workflow-runtime/scripts/workflow_orchestrator.py`。
- v0.4 workflow route 可通过 `wuyong-workflow-runtime/scripts/workflow_pattern_compiler.py` 把 active Slice Contract 编译成 Workflow Runtime Contract。
- v0.7 workflow route 可在第 3 项“分析代码”的 active slice 内，把 commit / branch / ref analysis 编译成 readonly ref matrix contract；随后可 run-dry / export host delegation packet。没有真实 worker evidence 时只能是 planned / host_delegation_required / unverified。
- v1.0 workflow route 可通过 `wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py` 生成 route packet、pattern recommendation、compile/run-dry plan 和 resume summary。
- v1.0.1 stabilization 只加固 wizard-facing bridge：`compile-from-wizard --run-dry` 先检查 foundation code root，缺失时返回 `planning_required` / `foundation_code_root_missing`；`build-wizard-route-packet` 可记录 provided refs / work_units / max_iterations 路径摘要但不粘贴原文；`branch_inference_status` 说明分支来自显式输入、task_kind 推断或 unknown fallback。
- v1.0 final hardening 只做 release readiness：route packet / workflow contract 输出默认必须在 runtime artifact root 下；显式 override 仍不能写 `codex_context`、`.git`、skill source 或 repo source paths；route id 包含输入哈希避免覆盖；`wizard_next_action_record` 是 wizard-facing 稳定消费字段；compiler / orchestrator / bridge CLI 与 metadata 一起检查。
- v1.1 forced wizard workflow mode：普通 `$wuyong-task-wizard` instruction-analysis route 默认进入 `managed-auto-readonly` 准备态，`workflow_auto_authorization_source=wizard-forced-workflow-runtime`，`auto_background_runtime=false`，`auto_agent_execution=false`；它会强制生成 workflow route control / route packet / compile 或 run-dry 准备建议，但不默认后台、不默认真实 agent、不默认越权写入。
- `auto_agent_execution=false` 只适用于 blank startup、clarification、plan-only、未授权执行或缺少 runnable Slice Contract 的准备阶段。它不得削弱 executable active slice 的并发义务；一旦 Slice Contract 可执行、Policy 允许、host delegation 可用且 ready independent work units >= 2，wizard 必须通过 `wuyong-habit` 请求 spawn / host-mediated delegation，或输出 Downshift Record。
- v1.1 可通过 `prepare-auto-workflow` 生成 auto workflow packet，通过 `start-auto-workflow` 推荐 `auto-run` 或 `start-background-runtime`。没有真实 auto agent backend 时必须输出 `auto_agent_driver_required` / `host_capability_required`，不得伪造 evidence 或声明 completed。
- v1.1 project-local `workflowd.py` 只是当前 implementation root 的 workflow state machine runtime，不是旧 Supervisor / broker / bridge，不提供 HTTP server、browser UI、tmux worker pool、worker commit / push 或 external-agent-driver 默认开启。
- `build-wizard-route-packet` 只用于显示下一步建议；它不执行 workflow、不启动 agents、不初始化 foundation，除非用户明确授权并通过单独 gate。
- `compile-from-wizard` 只在 active Slice Contract 边界完整时使用；wizard blank startup、clarification 和 plan-only 阶段不调用 compile / run-dry。
- `resume-from-wizard` 用于承接已有 workflow state，输出 audit / resume packet / next-action 的 wizard-friendly summary。
- v1.0 route record 可记录 `route_recommendation`、`route_modifier`、`builtin_modules`、`optional_modules`、`conditional_pending_modules`、`optional_discoverable_skills`、兼容字段 `optional_route_skills`、`recommended_pattern`、`branch_inference_status`、`foundation_status`、`workflow_contract_status`、`safe_to_compile`、`safe_to_delegate`、`provided_inputs`、`wizard_next_action_record`、`route_packet_path`、`route_packet_md_path`、`resume_packet_path`、`next_action` 和 `execution_claim: not_executed`。
- unknown task kind fallback 到 `takeover` 或 `needs-instruction-analysis` 必须写明推断依据；不代表自动执行，仍需 active Slice Contract、Policy Decision、Verification Gate 和用户授权边界。
- `compile-only` / `run-dry` 可在真实 delegation 前执行，但只生成 contract、plan、primitive contracts 和 prompt packets。
- 只有 active Slice Contract 可用后才启用；`run-dry` / `plan` 可以在 delegation 前运行。
- 实际 worker execution 仍保持 host-mediated 和 evidence-gated；无真实 delegation evidence 时不能声称 workflow executed / completed。
- cache / resume / checkpoint / route packet / finding confirmation / loop stop 都不能替代 Verification Gate。
- `managed-auto-within-contract` 写任务仍必须满足 allowed_files、no_touch、verification_command、Policy Decision、allowed path review 和 Verification Gate；commit / push / force push 始终 forbidden。

### Chrome Access optional route

- `wuyong-chrome-access` 是 optional_route_skill，不是 public menu item。
- 它只在用户显式要求控制普通已打开 Chrome、使用当前登录态访问授权 URL / domain、进行前台页面观察、凭据敏感只读检查、授权下载或 read-only worker 总结时启用。
- Chrome access 不通过菜单选择；普通 wizard route 不默认启用 chrome access。
- 默认模式是 `foreground-readonly`，只控制用户可见的前台 Chrome；不要求 remote debugging，不做静默后台浏览。
- request 必须包含 `requested_url`、`allowed_domains` / `allowed_url_prefixes`、`allowed_actions`、`requires_user_confirmation=true` 和 `raw_evidence_policy=artifact-root-only`。
- cookie/token 只能作为 credential-sensitive read-only：默认只允许 redacted metadata / presence / domain / expiry / synthetic metadata hash；raw cookie/token export 必须返回 `raw_credential_export_blocked`。
- 不读取 password fields，不导出 localStorage/sessionStorage raw values，不读取 authorization header，不复制 Chrome profile。
- 不默认 click/type/hotkey，不默认 submit/upload/purchase/send/delete/destructive action；这些请求必须被明确 policy gate 阻断或另行确认。
- 下载只允许 explicit download URLs / allowed domains / allowed URL prefixes，写入 `ARTIFACT_ROOT/chrome-access/<access_id>/` 并产出 `download-manifest.json`；高风险扩展名默认 blocked。
- read-only worker 只能接收 redacted artifacts、page observations、visible-text summary 和 download manifests；不得接收 raw credentials。
- v0.2 chrome-access route 必须启用 artifact root guard、worker credential sanitizer、gated `capture-visible-text` 和 `finalize-download`；worker request 中出现 raw credential marker 时必须 blocked，用户确认的下载文件必须复制进 `ARTIFACT_ROOT` 并记录 sha256。
- raw page observation、download manifest 和 credential redacted metadata 都属于 artifact；`codex_context` 只能写摘要和 artifact links。
- 它不提供 browser UI、public HTTP server、browser-facing endpoint、旧 Supervisor / broker / bridge 或 worker control plane。

### Delegation Decision Gate

wizard 在每个 executable active slice 开始执行前，必须先执行 Delegation Decision Gate。该 gate 用来判断显式并发 / workflow 意图是否需要 materialize work units，并防止可并行任务静默退化为单 agent。

该 gate 只能在 Context Intelligence Preflight、Slice Contract、Policy Decision 和执行边界完成后进入 work unit materialization。preflight 前的角色名、计划清单、长任务愿望或 checklist 不能算 ready work。

输入信号包括：

- 用户显式调用 `$wuyong-habit-full`。
- 用户显式调用 `$wuyong-habit-ultra`。
- 用户显式调用 `$wuyong-workflow-runtime`。
- 用户明确要求 workflow、dynamic workflow、多 agent、并行、verifier、tournament、loop 或并行验证。
- `route_modifier=workflow-runtime` 或 `route_modifier=ultra-workflow`。
- `required_route_skills` 包含 `wuyong-workflow-runtime`。
- 任务包含多个 deliverables，例如文档 + 图、图 + 描述、代码 + 测试、分析 + 报告、扫描 + verifier、ref matrix + synthesis、architecture diagram + written explanation + verification。
- 任务有多个独立信息来源，例如知识库、源码、测试、文档、页面观察或 artifact。
- 任务存在自然流水线，例如 facts extraction、artifact generation、integration、verification。
- 当前 active slice 中存在 read-only work units 或互不冲突写入目标。

强规则：

- 显式 `$wuyong-habit-full` 或 `$wuyong-habit-ultra` 是 strong delegation intent。
- 显式 `$wuyong-workflow-runtime` 是 strong workflow route intent。
- 用户明确要求 full / ultra / workflow / dynamic workflow / verifier wave / auditor wave 时，必须视为 strong delegation intent 或 strong workflow route intent，而不是普通 discipline hint。
- `$wuyong-habit-full` 不只是纪律标签，也是 delegation planning signal。
- `$wuyong-habit-ultra` 不只是“更认真”，也是 high parallelism planning signal。
- `$wuyong-workflow-runtime` 不只是文档规则，也是 workflow route signal。
- 使用 `$wuyong-habit-ultra` 且当前 active slice 可执行时，必须尝试启用真实多 agents：先 materialize semantic shard / worker / verifier / auditor work units，再计算 waves，并在 host 支持时请求 spawn / host-mediated delegation。
- `$wuyong-habit-ultra` 的 `spawn_decision=no_spawn`、`planning_required`、`blocked`、低于 baseline target、或未能 refill，都必须输出 Downshift Record；原因只能是 host capability、policy、dependency、conflict、capacity、serial critical section、verification bottleneck、contract violation 或 ready work units 不足。
- strong delegation intent + 至少 2 个 materializable work units 时，默认不得 silent no_spawn。
- 显式 full / ultra / workflow / 多 agents / 尽可能并发 / 自动补位 / agent 完成后继续启动时，必须设置 `continuous_refill=true`、`silent_no_spawn_allowed=false` 和 `no_refill_requires_downshift_record=true`。
- 如果 host 支持真实 subagent delegation，应 materialize ready work units，并交给 `wuyong-runtime-foundation.spawn-driver` 或 workflow-runtime host-mediated route。
- 如果 host 不支持真实 delegation，应输出 `host_capability_required`，并写 Delegation Downshift Record。
- 如果任务确实不可拆，应输出 materialization attempt 和 `no_spawn` reason，而不是静默单 agent。
- 如果同时显式调用 habit-full / habit-ultra 和 workflow-runtime，wizard 必须至少完成 route classification、pattern recommendation、work unit materialization、delegation decision，并在 `safe_to_compile=true` 时生成 run-dry / host delegation packet。

Parallelizable Deliverable Heuristic 命中时，wizard 必须尝试 materialize work units。只要用户要求多个产物、多个独立信息来源、自然流水线、独立写入目标，或显式要求 workflow / habit-full / habit-ultra，就应输出 `materialized_ready_work_units`。每个 work unit 至少包含：

```yaml
- work_unit_id:
  role:
  scope:
  scope_key:
  resource_class: readonly | write_candidate | verification | review | integration | control | handoff | release
  state: ready
  depends_on: []
  allowed_paths: []
  no_touch_paths: []
  risk_level: low | medium | high | critical
  allowed_reads:
  allowed_writes:
  expected_output:
  verification_hint:
  dependency:
  can_run_parallel: true | false
  conflict_boundary:
```

`allowed_reads` / `allowed_writes` / `dependency` 是 workflow-facing 兼容字段；进入 habit planner 前不能替代 canonical `allowed_paths`、`depends_on` 和 `state=ready`。`completed_work_unit_ids` / `failed_work_unit_ids` 中的终态 units 不能再次 refill，verifier 和 auditor units 都必须进入 refill 判断。若 workflow route 同时生成 `implementation-worker`、`integration-worker` 和 `verifier-worker`，integration / verification 必须依赖 implementation；只读 auditor 应以 `resource_class=readonly` + auditor role 参与并发 refill。

Delegation Decision Gate 输出字段必须出现在 Routing Decision Record、task-wizard 输出模板，以及 workflow route packet / runtime summary：

```yaml
delegation_decision:
  explicit_delegation_intent: true | false
  explicit_workflow_intent: true | false
  requested_habit_profile: lite | full | ultra | none
  canonical_habit_skill: wuyong-habit
  normalized_habit_profile:
  workflow_route_requested: true | false
  continuous_refill: true | false
  silent_no_spawn_allowed: true | false
  no_refill_requires_downshift_record: true | false
  materializable_work_unit_count:
  materialized_ready_work_units:
  independent_write_targets:
  conflict_risk:
  host_delegation_capability: available | unavailable | unknown
  spawn_decision: spawn | host-mediated-workflow | no_spawn | planning_required | blocked
  effective_target_agent_count:
  downshift_reasons:
  evidence_requirement:
```

输出要求：

- 如果 `explicit_delegation_intent=true` 且 `spawn_decision=no_spawn`，`downshift_reasons` 不能为空。
- 如果 `explicit_workflow_intent=true` 且 workflow route 没有 compile / run-dry，必须说明原因。
- 如果 `materializable_work_unit_count >= 2` 且 `spawn_decision=no_spawn`，必须说明 conflict、capability、policy 或 budget reason。
- 如果 `host_delegation_capability=unknown`，不得假装 `no_spawn` 是最优；应写 `host_capability_required` 或 `unknown`。
- 如果 `continuous_refill=true` 且 agent close / cleanup / post-wave 后仍有可运行 work units，必须尝试 refill；不能 refill 时必须输出 Downshift Record，不能静默降回 single-agent。
- 不得写“任务简单，所以不用多 agent”，除非同时输出 work unit materialization attempt、conflict / dependency / capability / budget reason 和 Delegation Downshift Record。
- role-only checklist 不能算 subagent evidence；真实 worker evidence 需要 `runtime_agent_id` 或 `spawn_call_id`。

### Agent Pool Continuity Gate

每次 worker wave 启动前、worker wave 结束后、关闭 / cleanup 后、进入或退出 Serial Critical Section 后，以及 resume / re-entry 后，wizard 必须重新执行 Agent Pool Continuity Gate。该 gate 只审查当前 active slice 的真实 agent pool，不继承上一 slice 的 active evidence。

Active Agent Pool Record 必须记录：

```yaml
active_agent_pool:
  continuity_gate_status: satisfied | partial | blocked | host_capability_required | not_required
  trigger: pre_wave | post_wave | post_cleanup | pre_critical_section | post_critical_section | resume | closeout
  runtime_agent_ids:
  spawn_call_ids:
  active_work_unit_ids:
  completed_work_unit_ids:
  closed_agent_ids:
  stale_agent_ids:
  verifier_units_available:
  auditor_units_available:
  evidence_links:
  invalid_evidence_reasons:
```

Serial Critical Section Record 用于记录必须单写者 / 单整合者执行的阶段，例如合并 diff、写共享文件、更新状态、publish package、commit / push 准备或跨 worker synthesis。临界区期间不得继续启动会写同一边界的 worker；临界区退出后必须重新执行 continuity gate。

```yaml
serial_critical_section:
  active: true | false
  owner_role:
  protected_paths:
  blocked_parallel_work_units:
  entry_reason:
  exit_condition:
  post_exit_continuity_gate_required: true
```

Verifier / Auditor Wave 是当前 active slice 内的只读核验 wave，不是完成证据本身。只有真实 delegation evidence 存在时，verifier / auditor 才能作为 agent evidence；其 finding 仍必须进入 Verification Gate。临界区退出后，如果仍存在 `>=2` 个可物化 readonly verifier / auditor units，必须执行 refill 或输出 Downshift Record，不能静默保持单 agent。

Downshift Record 必须在任何 `no_spawn`、低于 baseline、临界区后不 refill、host 不支持真实 delegation 或 verifier/auditor wave 未启动时输出：

```yaml
downshift_record:
  downshift_status: none | applied | blocked | host_capability_required
  from_target:
  to_target:
  reasons:
  host_delegation_capability:
  materialized_ready_work_units:
  refill_attempted:
  refill_decision: refill | no_refill | blocked
  verifier_or_auditor_units_remaining:
  evidence_requirement:
```

`host_capability_required` 表示当前 host 未提供真实 subagent delegation 能力或能力未知；此时不得用同会话角色扮演、分段 checklist、reviewer persona 或手写表格冒充真实 agent evidence。role-only checklist 永远不能增加 `spawned_agent_count`、`current_active_agent_count` 或满足 `agent_spawn_status`。

## Playdown Pipeline

大任务默认顺序 pipeline：

1. `code-map`
2. `interface-design`
3. `vertical-slice`
4. `test-complement`
5. `closeout-proposal`

规则：

- 默认 sequential only。
- 默认 one active slice at a time。
- 每次 slice 开始或完成时必须输出 `Slice Progress Ledger`，包含完整 slices 列表和当前执行位置。
- 默认 auto-continue 为 `auto-readonly`。
- read-only slices 可以在 `done` 后自动进入下一 read-only slice。
- write slice 需要 `allowed_files`、`no_touch`、`max_change_budget`、`verification_command`。
- failed / blocked / unverified / out_of_scope 停止 pipeline。
- `closeout-proposal` 默认 proposal-only。
- 不自动 commit、不自动 push、不自动 knowledge write。

auto-continue 档位：

- `manual-step`
- `auto-readonly`
- `auto-within-contract`
- `full-auto-playdown`

`auto-within-contract` 和 `full-auto-playdown` 只有用户明确确认后才能启用。

## Habit 定位

- `wuyong-habit` 是唯一 canonical habit implementation，内部 profile 为 `lite`、`full`、`ultra`。
- `wuyong-habit-lite`、`wuyong-habit-full`、`wuyong-habit-ultra` 继续可显式调用，但只作为 compatibility entries，并分别强制映射到 `wuyong-habit + profile=lite/full/ultra`。
- lite 默认用于单个普通 slice、小任务、普通 bugfix、局部只读分析和健康检查；baseline target preference 为 2。
- full 自动用于正式 long/playdown execution、多个顺序 slices、resume/checkpoint、跨 slice context、实现/验证/集成和最终 closeout；baseline target preference 为 4。
- ultra 只用于当前 active slice 可大型 semantic sharding 的场景，例如显式 ultra、全仓 code-map、接口 / 数据流全局分析、多模块独立审计或大型测试目录分析；baseline target preference 为 8。
- 2 / 4 / 8 是 baseline / initial target preference，不是无条件硬 floor。低于 baseline 的合法 downshift 不得仅因此 blocked，但必须输出 `downshift_reasons`。
- full 和 ultra 只影响当前 active slice 内的并发；Playdown 仍保持 `active_slice_limit: 1`，不得让不同 slices 无序并发。
- profile 选择、并发规划、agent evidence、cleanup 和 lifecycle gate 必须共享 `scripts/habit_concurrency.py`、`scripts/habit_gate.py`、`scripts/habit_agent_cleanup_gate.py` 和 `scripts/habit_runtime_registry.py` 的 canonical implementation。
- `agent_evidence` 必须包含每个 agent 的唯一 `runtime_agent_id` 或 `spawn_call_id`、work_unit_id、scope、role、status、one-line result 和 evidence links；role-only checklist、空 evidence、重复 id 或 partial spawn status 不能算 active evidence。
- habit agent evidence 不能作为完成证据，仍必须通过 verification gate。
- 三种 profile 在 plan-only、澄清问题和 blank wizard startup 阶段都不 spawn agents，并应输出 `spawn_decision: no_spawn`、`spawn_batch_size: 0`、`effective_target_agent_count: 0`。
- habit activation 本身不默认写 context、不默认写 knowledge、不默认 commit / push；context/artifact roots 只能在 Root Layout Detection、Policy Decision 和授权边界满足后写入。
- runtime 无真实 delegation 时，activation status 必须 partial / blocked，不得回退成同会话角色扮演。

### V7.3 Adaptive Concurrency Contract

- adaptive concurrency 是 contract / gate / metadata planner 和 bounded wave plan，不是旧 Supervisor / broker 恢复，也不是真实 runtime scheduler。
- ready work 必须 materialize 成 work unit；角色名、抽象分片愿望或未拆解 longform 计划不能算 ready work。
- 每个 work unit 至少包含 `work_unit_id`、scope、allowed/no-touch 路径边界、`depends_on`、risk 和 verification hint。
- planner 必须输出 conflict-free `serialization_waves`，并区分当前可跑的 `runnable_now`、因依赖 / 冲突 / 容量 / 风险 / task ceiling 推迟的 `deferred_work_units`，以及当前可并发宽度 `runnable_width`。
- `desired_target_agent_count` 可以高于 2 / 4 / 8 baseline preference，但 `effective_target_agent_count` 必须是有限 cohort 目标，且受 materialized work units、runtime capacity、risk、conflict 和 `task_agent_ceiling` 约束；当前可立即分配的 batch 由 `runnable_now`、`runnable_width` 和 `spawn_batch_size` 约束。
- `no_static_agent_ceiling` 只表示没有 mode 静态硬上限，不表示无限 spawn；legacy run 缺失该字段时必须显示 `unknown`，不能默认 true。
- codexmgr 是 adaptive concurrency metadata 的 canonical local UI / SQLite authority，只展示 metadata、summary 和 artifact links，不提供 spawn / kill 或 shell / git / tmux / browser / commit / push 入口。

## 执行 Gate

执行前必须检查：

- 当前 slice 是否只有一个 `primary_goal` 和一个 `primary_output`。
- 写操作是否有 `allowed_files` / `allowed_writes` / `no_touch`。
- 是否超出 `max_change_budget`。
- 是否需要业务判断。
- 是否有 `verification_command` 或明确 `done_when`。

缺任一关键条件时：

- 缺写入边界：`blocked`
- 缺验收：`unverified`
- 超预算：`out_of_scope`
- 需要业务判断：`blocked`

## Verification Gate

完成声明前必须有 Verification Gate：

- 验证命令已运行，或等价验收标准已人工 / 静态审查满足。
- 验证失败则当前 slice 不能 `done`，并停止 pipeline。
- 没有验证证据时不能写 PASS、completed、done 或 verified。
- 行为代码 diff 缺少测试共变更证据、manifest 记录或明确 waiver 时，completion decision 不能是 `done` / fully verified。
- 健康检查命令未运行时 final decision 只能是 pending / blocked / unverified。

## 按需读取

- `wuyong-task-wizard/internal-modules/wuyong-slice-contract/MODULE.md`：生成或校验 Slice Contract 时读取。
- `references/routing-matrix.md`：需要选择 route slice template 时读取。
- `wuyong-task-wizard/internal-modules/wuyong-task-playdown/MODULE.md`：wizard 默认需要 playdown decomposition、serial task 判定或跨 slice pipeline 时读取；完整 Playdown Pipeline 只在大任务或存在串行依赖时展开。
- `wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md`：执行阶段确实需要 habit profile resolution、adaptive concurrency、cleanup 或 evidence lifecycle 时读取。
- `wuyong-task-wizard/internal-modules/wuyong-habit-lite/MODULE.md` / `wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md` / `wuyong-habit-ultra/SKILL.md`：只有用户显式调用旧入口或需要检查兼容入口说明时读取。
- `wuyong-runtime-foundation/SKILL.md`：需要 runtime core、spawn driver、worktree adapter、agent result cache、runner primitives、readonly ref analysis 或 project-local foundation init 时读取。
- `wuyong-workflow-runtime/SKILL.md`：executable wizard route 默认把 workflow-runtime 作为全局 controller；需要动态 workflow orchestration、verifier wave、tournament、loop-until-done、route packet 或 host delegation packet 时读取深层文档。
- `wuyong-optimize-test/SKILL.md`：写代码、修 bug、补测试、formal vertical slice 或 publish package 需要测试共变更检查时读取。
- `templates/task-wizard-output-template.md`：信息足够时按该模板输出。

## 交付与验证

最终交付必须包含：

- 改动文件。
- 实际变化。
- 验证命令和结果。
- 当前系统时间，使用本机系统时间并包含时区或 UTC offset。
- 当前 slice 状态。
- 是否允许进入下一 slice。

最低验证：

```bash
bash wuyong-task-wizard/scripts/macos/self-test.sh
python3 scripts/run_task_wizard_selftest.py
```

## Routing Decision Record

- selected_route_source: instruction-analysis / explicit-optional-route / task-context-resume / removed-public-menu
- selected_menu_branch: not_applicable_menu_removed
- matched_intent:
- route_slice_template:
- route_modifier: none / workflow-runtime / ultra-workflow
- execution_intensity: normal / ultra
- builtin_modules:
- optional_modules:
- conditional_pending_modules:
- optional_discoverable_skills:
- optional_route_skills:
- explicit_skill_calls:
- slice_id:
- primary_goal:
- primary_output:
- slice_progress_ledger:
  - lifecycle_event:
  - current_slice_index:
  - total_slice_count:
  - current_slice_id:
  - previous_slice_id:
  - next_slice_id:
  - may_advance_to_next_slice:
  - slices:
- execution_gate:
- verification_gate:
- workflow_route:
  - route_recommendation:
  - recommended_pattern:
  - safe_to_compile:
  - safe_to_delegate:
  - wizard_next_action_record:
- delegation_decision:
  - explicit_delegation_intent:
  - explicit_workflow_intent:
  - requested_habit_profile:
  - canonical_habit_skill: wuyong-habit
  - normalized_habit_profile:
  - workflow_route_requested:
  - continuous_refill:
  - silent_no_spawn_allowed:
  - no_refill_requires_downshift_record:
  - materializable_work_unit_count:
  - materialized_ready_work_units:
  - independent_write_targets:
  - conflict_risk:
  - host_delegation_capability:
  - spawn_decision:
  - effective_target_agent_count:
  - downshift_reasons:
  - evidence_requirement:
- active_agent_pool:
  - continuity_gate_status:
  - trigger:
  - runtime_agent_ids:
  - spawn_call_ids:
  - active_work_unit_ids:
  - completed_work_unit_ids:
  - closed_agent_ids:
  - stale_agent_ids:
  - verifier_units_available:
  - auditor_units_available:
  - evidence_links:
  - invalid_evidence_reasons:
- serial_critical_section:
  - active:
  - owner_role:
  - protected_paths:
  - blocked_parallel_work_units:
  - entry_reason:
  - exit_condition:
  - post_exit_continuity_gate_required:
- downshift_record:
  - downshift_status:
  - from_target:
  - to_target:
  - reasons:
  - host_delegation_capability:
  - materialized_ready_work_units:
  - refill_attempted:
  - refill_decision:
  - verifier_or_auditor_units_remaining:
  - evidence_requirement:
- verifier_auditor_wave:
  - wave_status:
  - readonly_work_units:
  - independent_findings_required:
  - verification_gate_required:
- foundation_components:
- runtime_foundation_status:
- spawn_driver_status:
- worktree_adapter_status:
- agent_result_cache_status:
- runner_primitives_status:
- blocked_reason:
