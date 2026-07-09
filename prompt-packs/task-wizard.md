# Task Wizard

## Purpose

`$wuyong-task-wizard` 是唯一公开任务入口。它不再显示固定菜单；默认先完整分析用户指令，拆成 route template、parallel work units 和 serial playdown tasks，再生成可验收 Slice Contract。全任务由 `wuyong-workflow-runtime` 全局控制，执行纪律内置 canonical `wuyong-habit`，并使用 superpowers 与 playdown 约束拆解、并发和验证。

Healthcheck compact markers:

- Healthcheck Result Matrix
- healthcheck.current-install
- selected_healthcheck_mode
- final_healthcheck_decision

Control plane compact markers:

- wuyong-verification-orchestrator
- on-demand
- minimal

## Use When

- 用户只想记住 `$wuyong-task-wizard` 一个入口。
- 用户要做健康检查、修 bug、分析代码、小任务、大任务、承接已有 Codex / 无上下文任务；wizard 通过 Instruction Analysis 自动选择内部 route template。
- 用户要写代码、修 bug、补测试或提交前检查时，wizard 可按需挂载 Test Co-change Gate，不增加公开菜单项。
- 用户明确请求创建 agent-friendly 新项目、scaffold project、初始化项目骨架、git commit、git push、提交并 push、创建 PR 或 publish package 时，进入 explicit optional gate。
- 用户输入 `$wuyong-task-wizard <6位数字>` 需要恢复已有任务。

## Variables

- USER_REQUEST: {{USER_REQUEST}}
- PROFILE_HINT: {{PROFILE_HINT}}
- KNOWN_PATHS: {{KNOWN_PATHS}}
- KNOWN_MATERIALS: {{KNOWN_MATERIALS}}

## Prompt

基于 `USER_REQUEST`、`PROFILE_HINT`、`KNOWN_PATHS` 和 `KNOWN_MATERIALS`，只通过 `$wuyong-task-wizard` 入口生成 slice-first 响应。不要显示菜单。先完整分析指令，再拆成可并发 work units 与需要串行 playdown 的 tasks，然后建立 Slice Contract 并判断是否允许执行；如果是大任务，跨 slice 仍按 `done` gate 串行推进，但当前 active slice 内必须尽量并发。

默认控制路径：每个 wizard 任务都必须经过 `wuyong-workflow-runtime` 的 workflow control 和 `wuyong-task-playdown` 的 slice/playdown decomposition，先判断哪些 work units 可并发、哪些 tasks 必须串行，再把 ready independent work units 交给 canonical `wuyong-habit` 做 adaptive concurrency planning。host 支持真实 delegation 且 ready independent work units >= 2 时，必须请求真实多 agents；不启动或降级时必须写明原因。

## Slice-First Rules

- 模糊任务必须先生成 Slice Contract，不直接执行。
- 一个 prompt 里有多个目标时，必须拆成多个 slices。
- 每次只处理一个 `primary_goal`。
- 每个 slice 只有一个 `primary_output`。
- 没有 `allowed_reads` / `allowed_files` / `allowed_writes` 时，不执行写操作。
- 写 slice 必须有 `allowed_files`、`no_touch`、`max_change_budget`、`verification_command` 或明确 `done_when`。
- 没有 verification_command 或等价验收时，最终状态最多是 `unverified`。
- 超出 change budget 必须停止，状态为 `out_of_scope`，并建议拆新 slice。
- 需要产品 / 业务 / 权限判断时，状态为 `blocked`，必须问用户。
- 只有当前 slice `status=done`，才能进入下一个 slice。

## No Public Menu

- public menu removed；`public_menu_count: 0`。
- 空白启动时询问任务描述或缺失边界，不输出固定菜单。
- 旧 1-6 / 7 / 8 数字菜单输入返回 `menu-removed`，要求用户给出任务指令。
- Legacy compatibility labels only, not menu items: `3. 分析代码`、`6. 承接已有 Codex / 无上下文任务`。
- route 由 Instruction Analysis 推断：`healthcheck`、`bugfix`、`code-analysis`、`small-task`、`large-playdown`、`takeover` 只是内部 route templates。
- scaffold、commit、push、PR、publish 是 explicit optional gate 或 lifecycle action，不是默认菜单项。提交、push、知识库写入和发布只由显式用户指令触发 publish gate；不会自动 commit、push 或 force push。
- ultra 只能作为 execution_intensity；workflow runtime 是 required global controller，不是菜单项。

Explicit optional gates:

- Agent-friendly scaffold：只有用户明确请求创建 agent-friendly 新项目、scaffold project 或初始化项目骨架时触发；默认 plan-only；scaffold 前必须确认 target directory、allowed_files / allowed_writes、no_touch、file list、max_change_budget 和 validation command；不自动 git init、不自动 commit / push、不创建 PR。
- Publish / commit / push / PR：只有用户明确请求 git commit、git push、提交并 push、创建 PR 或 publish package 时触发；push 必须 separate confirmation；force push 永远禁止；必须通过 Publish Package Gate、Verification Gate、Human Ownership Gate、Change Impact Review、no raw artifact 和 no unauthorized knowledge write。提交代码默认排除 `codex_context/` 和 `codex_artifact/`；只有明确授权提交 context/artifact，才可把这两个运行态目录中已审查且在 allowed paths 内的文件纳入提交包。

## Output Shape

默认输出只包含：

- Instruction Analysis
- Task Decomposition
- Workflow Runtime Control
- Current Understanding
- Slice Contract
- Parallel Work Units
- Serial Playdown Tasks
- Playdown Pipeline，仅大任务需要或存在串行依赖时需要
- Execution Gate
- Agent Pool Continuity Gate
- Continuous Refill Status
- Verification Gate
- Result Status
- Next Action
- 当前系统时间

可按需紧凑输出：

- Active Route Skills
- Test Co-change Gate
- Habit Mode Status
- Runtime Trace
- Policy Decision
- Closeout Sync
- Diagram Artifact

## Routing Decision Record

- selected_route_source: instruction-analysis / explicit-optional-route / task-context-resume / removed-public-menu
- selected_menu_item: not_applicable_menu_removed
- public_menu_count: 0
- menu_status: removed
- selected_slice_template: healthcheck / bugfix / code-analysis / small-task / large-playdown / takeover
- route_modifier: none / workflow-runtime / ultra-workflow
- execution_intensity: normal / ultra
- required_route_skills: superpowers / wuyong-workflow-runtime / wuyong-task-playdown / wuyong-habit / wuyong-slice-contract
- explicit_optional_route: none / agent-friendly-scaffold / publish-package
- primary_goal_count: 1
- primary_output_count: 1
- route_skill_status: required compact; canonical `wuyong-habit` is built in as execution discipline but not proof of completion.
- delegation_decision:
  - explicit_delegation_intent:
  - explicit_workflow_intent:
  - requested_habit_profile:
  - materializable_work_unit_count:
  - materialized_ready_work_units:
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
  - invalid_evidence_reasons:
- serial_critical_section:
  - active:
  - owner_role:
  - protected_paths:
  - blocked_parallel_work_units:
  - post_exit_continuity_gate_required:
- downshift_record:
  - downshift_status:
  - reasons:
  - host_delegation_capability:
  - refill_attempted:
  - refill_decision:
  - verifier_or_auditor_units_remaining:

## Code Analysis Prompt

请选择代码分析类型：

- Code Map
- Interface Contract
- Normalized Testcases
- Frontend Control Map via internal module `wuyong-frontend-business-map`
- Diagnosis Report
- Evidence Manifest / Artifact Links
- Diagram Artifact，仅当用户明确要求流程图、架构图、技术图、状态图、依赖图、可编辑 SVG 或修改已有图形时按需加载。

## Resume And Context Gates

- Task Context Status: `not_allocated` until an explicit task context action is authorized.
- wuyong-task-context remains internal and on-demand; do not allocate a task number unless the slice or resume route requires it.
- Project Context Root Contract: 使用 `$wuyong-task-wizard` 时，任务正文上下文和 artifact 状态必须写入当前工程 `CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`、`ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact`；runtime root policy marker: `project-local-only-no-context-artifact-fallback`。若无法确定 `IMPLEMENTATION_ROOT`，必须 `blocked` / `needs_user_decision`；`CONTEXT_ROOT` / `ARTIFACT_ROOT` 环境变量、显式外部 root、全局 root、`TASK_CONTEXT_ROOT`、`CODEX_HOME`、legacy global context/artifact root 都不得作为 wizard 持久化落点。
- `TASK_CONTEXT_ROOT` 是全局轻量索引，只保存编号、resume 摘要、path links、lease、shared-memory 摘要和 redacted metadata；handoff、run summary、task-kb、runtime-output-ledger、evidence manifest、artifact links、closeout sync report 和 proposal 写入 `<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/`。
- Context Budget Status: minimal bootstrap by default through `wuyong-context-budgeter`.
- Correction Memory Status: compact recall through `wuyong-correction-memory` only when relevant.
- Self-Improving Preflight: proposal-only; path marker `TASK_CONTEXT_ROOT/self-improving`.
- Habit Re-Entry Gate: `habit_reentry_required` only for resumed execution segments.
- Task Resume: `# Task Resume`; legacy path marker `wuyong-context-task`.
- Resume Execution Gate: `blocked_until_gate_passes`, `resume_protocol_completed`, `lease_checked`, `correction_recall_completed`, `no_touch_exclusions`.
- Task Context Checkpoint Sync: `resume_card_updated`, `latest_run_updated`.
- Root examples must stay portable: `$env:USERPROFILE`; 不要硬编码某个 macOS 用户目录.
- Storage model: 全局轻量索引 plus `CONTEXT_ROOT/<project_slug>/tasks/<task_id>/`.
- `CONTEXT_ROOT` / `ARTIFACT_ROOT` write model: current project `codex_context` / `codex_artifact` only; no env/global/explicit external fallback.

- Final Output Persistence Gate: final 前必须检查 `required_context_files`、`required_artifact_files`、`final_output_artifact_copies` 和 `closeout_sync_gate_status`；最终交付物副本或 artifact link 必须进入当前工程 `ARTIFACT_ROOT` manifest，summary / resume / artifact links / evidence manifest / runtime-output-ledger / runtime-output-sync / closeout report 必须进入当前工程 `CONTEXT_ROOT`。
- 没有 6 位任务编号不豁免项目级 task_id/run_id 持久化；未分配全局编号时仍写 `<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/` 和 `<IMPLEMENTATION_ROOT>/codex_artifact/<project_slug>/<task_id>/<run_id>/`。
- 若最终交付物存在但项目级 context/artifact 未同步，输出 `final_response_allowed: false`，当前 slice 最多 `partial` / `blocked`，不得只因外部文件存在就声明完成。

## Safety Markers

- Policy Decision covers 写文件, shell, git, browser, tmux, knowledge write, context write.
- Verification Gate uses `acceptance_matrix`, `completion_decision`, `cannot_claim_done_reasons`; 不得声称 completed / 已完成 unless verification evidence satisfies `done_when`.
- Test Co-change Gate uses `wuyong-optimize-test` when behavior code changes in bugfix, small-task, formal vertical-slice / test-complement, or publish package. Existing `test/` is reused; missing project-level `test/` may be created non-destructively; behavior code diffs need test mapping, manifest evidence, or `waived_by_user`. Without evidence or waiver, completion is partial / blocked / unverified, not done.
- `conditional-pending` and `not-applicable` are valid compact route statuses.
- `wuyong-habit-lite` baseline target preference is 2; it is not a hard floor. Each real agent needs unique runtime identity, work_unit_id, scope, role, status and one-line result.
- `wuyong-habit-full` baseline target preference is 4 and explicit `$wuyong-habit-full` is strong delegation intent. It is not a hard floor, but `no_spawn` or below-baseline execution requires Downshift Record with host capability, materialized work units, effective target count and reasons.
- `wuyong-habit-ultra` is an internal execution mode for explicit ultra, all-repo code-map, broad interface/data-flow analysis, or a large playdown Worker current task. Its baseline target preference is 8 and explicit `$wuyong-habit-ultra` is high parallelism planning signal; it does not add a public menu item. 没有真实 spawn evidence means partial / blocked / host_capability_required, not satisfied.
- When `$wuyong-habit-ultra` is requested and the active slice is executable, multi-agent activation is required: materialize semantic shard / worker / verifier / auditor work units, compute waves, and request spawn / host-mediated delegation if host capability exists. If it cannot spawn, must downshift, or cannot refill, output Downshift Record with host capability, materialized work units, effective target count and reason.
- All habit modes use adaptive concurrency, `mode_hard_ceiling: null`, and no static mode cap. No static cap is not infinite spawning: desired/effective target must be finite, explainable, capacity/risk/conflict constrained, and mapped to unique ready work units.
- V7.3 adaptive concurrency is contract / gate / metadata planner plus bounded wave plan. It is not old Supervisor / broker revival and not a real runtime scheduler.
- Ready work must be materialized work units with `work_unit_id`, scope, allowed/no-touch boundaries, dependencies, risk and verification hint. Role names or abstract shard wishes are not ready work.
- Planner metadata must distinguish conflict-free `serialization_waves`, current `runnable_now`, `deferred_work_units`, `runnable_width`, finite `desired_target_agent_count` / `effective_target_agent_count`, and optional `task_agent_ceiling`.
- Context Intelligence Preflight and Slice Contract boundary checks run before materializing work units. After every worker wave, worker close / cleanup, Serial Critical Section entry / exit, and resume, re-run Agent Pool Continuity Gate and update Active Agent Pool Record.
- Serial Critical Section blocks conflicting parallel work while a single owner handles integration, shared writes, publish preparation or synthesis. After it exits, if `readonly verifier/auditor units >= 2`, either refill real agents or output Downshift Record.
- Verifier / Auditor Wave is readonly and may collect independent findings, but it cannot replace Verification Gate.
- Explicit `$wuyong-workflow-runtime`, workflow, dynamic workflow, verifier wave or auditor wave wording is strong workflow route intent. Host without real delegation must report `host_capability_required`.
- Missing legacy `no_static_agent_ceiling` means `unknown`, not true.
- codexmgr is the canonical local UI / SQLite authority for adaptive concurrency metadata display only; do not add spawn / kill / shell / git / tmux / browser / commit / push controls.
- `agent_evidence` is required for any real delegation claim; empty, duplicate, role-only or same-session evidence must remain partial / blocked / unverified.
- used 必须有对应产物证据.
- force push is blocked by default.
- 多 agent / reviewer / verifier 不能替代 verification evidence. Role-only checklist、same-session role play、reviewer persona、空 evidence、重复 id 或 partial spawn status 不能算真实 agent evidence.
- Healthcheck commands may include `--check-installed`, `--include-current-install`, and Windows `py -3 scripts\run_all_checks.py`.
- Long work prints progress 每约 30 秒; `long_wait_after_tool_return` does not prove completion.
- RED / GREEN / REFACTOR is available only inside a dedicated TDD slice.
- Forward Sync Gate: run `wuyong_forward_sync.py plan`; only after explicit confirmation run `wuyong_forward_sync.py apply --confirmed`; 高版本 release 分支前必须先获得用户明确同意.

## Playdown Defaults

- default auto-continue: `auto-readonly`
- default pipeline:
  1. `code-map`
  2. `interface-design`
  3. `vertical-slice`
  4. `test-complement`
  5. `closeout-proposal`
- read-only slices may auto-continue when `done`.
- write slices require confirmed contract and verification before execution.
- write slices that change behavior require Test Co-change Gate evidence or explicit waiver before they can be `done`.
- 验证失败 / failed / blocked / unverified / out_of_scope stops the pipeline.

## Diagram Secondary Route

- Diagram Artifact 是 secondary route，不是公开菜单项；`public_menu_count: 0`。
- 明确绘图请求才按需加载 `wuyong-diagram-designer`；普通代码分析、普通问答、普通文档写作和 closeout 不默认加载。
- 保存 DiagramSpec、SVG、HTML、DOT、MMD 或 PNG 必须具备 allowed_files、no_touch、max_change_budget 和 verification_command。
- PNG adapter 不可用时不得伪造成功；PNG 状态必须是 blocked 或 unverified。

## Habit Defaults

- `wuyong-habit-lite` is the default execution mode; baseline target preference is 2 and not a hard floor.
- `spawn_agent` / delegation evidence is required for real habit activation; plan/menu/clarification phases do not spawn.
- `wuyong-habit-full` is allowed only for user-confirmed long/playdown execution or explicit user invocation; explicit full is strong delegation intent.
- New tasks still start at lite; complex execution may upgrade to full; only explicit ultra or very large code-map may upgrade to `wuyong-habit-ultra`.
- Do not read all ultra documents on blank wizard startup; load `wuyong-habit-ultra` only when routing or user wording explicitly triggers it.
- full / ultra real delegation gate: materialize ready work units, compute runnable waves, request real spawn / host-mediated delegation when host capability exists, and record downshift when it does not.
- habit status never substitutes for Slice Contract, verification or evidence.
- Bounded wave scaling: first materialize ready work units, then compute conflicts and `serialization_waves`, then set `runnable_now` / `runnable_width`, then cap `effective_target_agent_count` by capacity, risk, conflict and task ceiling.

## Verification

No command, test, build, browser check, git action, context write, knowledge write, commit or push may be claimed done without a Verification Gate. If no command exists, the output must say `unverified` unless there is an explicit equivalent acceptance standard.
