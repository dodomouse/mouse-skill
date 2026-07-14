# Routing Matrix

This matrix is a route slice template map. It selects the default slice shape from Instruction Analysis instead of expanding each route into a long skill chain or public menu.

本矩阵只用于 wizard 内部路由。新版路由重点是完整分析指令、生成哪种 Slice Contract、拆出哪些 parallel work units / serial playdown tasks，并强制经过 `wuyong-workflow-runtime` admission/control。

Default Workflow Runtime / Playdown Decomposition Gate:

- Every executable `$wuyong-task-wizard` route must pass through `wuyong-workflow-runtime` admission/control and `wuyong-task-playdown` decomposition before execution. Blank/question/clarification/plan-only input does not enter admission.
- The gate must classify `parallel_work_units`, `serial_playdown_tasks`, and blocked / needs-user-decision items for the current active slice.
- Ready independent work units must be handed to canonical `wuyong-habit` for adaptive concurrency planning; host-capable slices with at least two ready independent work units must request real multi-agent delegation.
- If wizard does not spawn / delegate after this default gate, the Routing Decision Record must preserve the materialization attempt and the downshift reason.

## Instruction Intent To Slice Template

| route template | 默认 slice template | 指令分析信号 | 必填条件 | 默认禁止 |
| --- | --- | --- | --- | --- |
| `healthcheck` | `healthcheck-slice` | 健康检查、自检、安装 / 版本 / registry 检查 | 检查范围、平台、verification command | 未运行命令写 PASS、修改业务代码 |
| `bugfix` | `bugfix-slice` | bug、报错、复现、失败、修复、regression | Repro / Failure Signal、Minimal Fix、Test Co-change Gate、Verification Command | broad refactor、dependency update、unrelated cleanup、触碰 no_touch |
| `code-analysis` | `readonly-analysis-slice` | 分析代码、代码依赖、接口、数据流、测试覆盖、架构图 | analysis target、allowed read paths、one primary output | code modification、destructive command、knowledge write |
| `small-task` | `vertical-slice` | 小功能、小任务、加一个、实现、补测试 | one primary_goal、allowed_files、no_touch、change budget、Test Co-change Gate、verification command | 多目标合并、跨模块实现、无验证 done |
| `large-playdown` | `playdown-plan-slice` | 大项目、长任务、多阶段、迁移、需要拆分执行 | plan-only first、playdown pipeline、每个 slice 有 contract、default pipeline | formal execution before approval、parallel without materialized independent work units、自动 commit / push |
| `takeover` | `takeover-readonly-slice` | 承接、继续 6 位任务、无上下文、恢复现场、接管 Codex 任务 | freeze status、allowed reads、one takeover report | 未重建现场直接继续、删除、reset、clean、commit / push |

public menu removed：`public_menu_count: 0`。Agent-friendly scaffold、commit、push、PR 和 publish 是 explicit optional gate，不是默认菜单项。

## Public Entry And Modifier Normalization

| 输入 | 规范化结果 | lifecycle |
| --- | --- | --- |
| `$wuyong-task-wizard <task>` | task-wizard | wizard only |
| `$wuyong-task-wizard $wuyong-workflow-runtime <task>` | `route_modifier=workflow-runtime` | wizard only |
| `$wuyong-task-wizard $wuyong-habit-ultra <task>` | `habit_profile=ultra` | wizard only |
| `$wuyong-task-wizard $wuyong-loop-task <task>` | `route_modifier=bounded-loop` | wizard only |

只有 `wuyong-task-wizard` 是 public entry；三个显式 modifier 都是 public modifier surface，但不创建独立 lifecycle。所有 executable route 先得到 `control-only | contract-required | full-runtime | blocked` admission；`control-only` 必须是 `no-runtime-artifact`。

旧数字菜单输入为 parse-compatible removed input，必须返回 `menu-removed` 或要求用户提供自然语言任务指令。Ultra 是公开 modifier，但只影响 canonical habit profile；workflow runtime 是 required admission/controller 与显式 modifier，都不是菜单项。

## Explicit Optional Routes / Gates

| 显式动作 | route id | slice template | 触发条件 | 必填确认 | 默认禁止 |
| --- | --- | --- | --- | --- | --- |
| Agent-friendly scaffold | `new-project.agent-friendly` | `agent-friendly-project-slice` | 用户明确请求创建 agent-friendly 新项目、scaffold project 或初始化项目骨架 | target directory、allowed_files / allowed_writes、no_touch、file list、max_change_budget、validation command | 未授权写入、覆盖已有文件、初始化 git、commit / push、PR creation |
| Publish / commit / push / PR | `publish.push` | `publish-package-slice` | 用户明确请求 git commit、git push、提交并 push、创建 PR 或 publish package | commit_package、files_to_stage、verification_evidence、Test Co-change Gate when behavior code changed、Change Impact Review、Human Ownership Gate、no raw artifact、no unauthorized knowledge write、no force push | commit by default、push by default、force push、提交 raw evidence、未授权知识库写入 |

Explicit optional route 不改变 `public_menu_count: 0`。route engine 可以识别这些 lifecycle command，但必须先返回 optional gate，不能把它们当成默认授权。

## Secondary Route Matrix

| 二级 route id | 所属 route template | 触发条件 | 可进入 used 的 route skill | used 必备产物证据 | 默认禁止 |
| --- | --- | --- | --- | --- | --- |
| `small-task.external-reference-review` | 开发小项目 / 小任务 | 用户要求分析外部文章、PDF、网页、GitHub README、外部项目说明、论文、报告或第三方 skill / 工具介绍，并判断对 `aiskill` 或当前项目的借鉴意义。 | `wuyong-external-reference-intake`; `wuyong-knowledge-router`; `wuyong-evidence-guardian`; `wuyong-closeout-sync`; 必要时 `wuyong-skill-auditor` 为 `conditional-pending` | Source Card + Claim Map + Adoption Matrix + No-Vendor Decision + Knowledge / Skill Update Proposal | 新增一级菜单、复制全文、vendor 源码、自动安装工具、未验证写 `KNOWLEDGE_ROOT`、把营销稿当事实 |
| `writing.factual` | 开发小项目 / 小任务；开发大项目 / 长任务 | 用户要求写事实类文章、技术文章、方案文章、SEO 文章、基于来源证据的非虚构稿件，且任务是 `factual_claim_heavy`。 | `writer-system` Factual Writing Engine | Factual Writing Plan + source / claim boundary + draft / revision artifact + verification notes | 把旧事实类写作 adapter 当默认主路由、无来源边界写事实声明 |
| `code-analysis.diagram` | 分析代码 | 用户要求阅读现有逻辑、分析代码关系，并输出 Architecture Diagram、Flowchart、Technical Diagram、State Machine Diagram、Dependency Graph 或其他 Diagram Artifact。 | `wuyong-diagram-designer`; 可与 `wuyong-code-map`、`wuyong-interface-designer`、`wuyong-frontend-business-map` 配合 | DiagramSpec + SVG/HTML 或交换格式 + validation report；默认只读 | 普通代码分析默认加载、无图形意图加载、未验证写 pass、把渲染成功当业务功能完成 |
| `small-task.diagram` | 开发小项目 / 小任务 | 用户明确要求创建图形源文件、保存 SVG/HTML/JSON/DOT/MMD/PNG，或修改已有图形文件。 | `wuyong-diagram-designer`; `wuyong-policy-enforcer`; `wuyong-verification-orchestrator` | DiagramSpec + SVG/HTML + manifest + validation report + 必要时 patch summary | 缺少 allowed_files / no_touch / max_change_budget / verification_command 时写文件、PNG adapter 缺失时伪造成功 |
| `large-playdown.diagram` | `large-playdown` | 图形是大型任务中的独立 slice，例如最终架构图、流程图、状态图或工程信息图。 | `wuyong-diagram-designer`; `wuyong-task-playdown`; `wuyong-verification-orchestrator` | 独立 diagram slice contract + DiagramSpec + rendered artifact + validation report | 绕过 plan-only、未物化 work units 就并发、未完成当前 slice 进入下一 slice |
| `takeover.diagram` | 承接已有 Codex / 无上下文任务 | 用户要求重建已有项目现状、可视化现有代码关系、流程或依赖。 | `wuyong-diagram-designer`; 可与 `wuyong-code-map` 配合 | 只读事实来源 + DiagramSpec + validation report | 未冻结现场直接写文件、根据视觉位置猜测业务含义 |
| `closeout.diagram` | closeout proposal | 只有用户要求生成最终架构图、交付图、变更图或 Diagram Artifact 时加载。 | `wuyong-diagram-designer`; `wuyong-closeout-sync`; `wuyong-verification-orchestrator` | Diagram Artifact 状态块 + validation report + known limitations | 成为每个 closeout 默认模块、把 diagram 当新增公开入口 |
| `execution.runtime` | 开发小项目 / 小任务；开发大项目 / 长任务；修 bug | `task_type == execution`、显式 runtime execution intent，或 workflow-runtime 已物化需要真实系统执行的 `work_unit`。 | `wuyong-workflow-runtime`; `wuyong-runtime-execution`; `wuyong-verification-orchestrator`; 必要时 `wuyong-ci-adapter` | `work_unit` + `aiskill.runtime_bridge.execute(work_unit)` result + state_change + observation + ARTIFACT_ROOT evidence + independent Verification Gate | 只有 plan 没 execution、只有 test 没 runtime、只有 log 没 state_change、mock / simulate、self-judged success、无 observation 或 raw evidence 写入 Markdown context |
| `execution.test-cochange` | bugfix / small-task / formal vertical-slice / test-complement / publish.push | 行为代码改动、补测试、修 bug、发布前检查或显式调用 `wuyong-optimize-test`。 | `wuyong-optimize-test`; 必要时 `wuyong-testcase-normalizer`; `wuyong-tdd-slice`; `wuyong-ci-adapter`; `wuyong-verification-orchestrator` | `test/` root status + `test/test-manifest.json` mapping + source/test file relation + verification command + evidence or waiver | 新增公开菜单、docs-only 强制测试、无测试证据写 done、把 `tests/` 历史目录强行迁移到 `test/`、伪造 runner pass |

二级 route 不新增 task-wizard 公开菜单。用户仍从 `$wuyong-task-wizard` 进入，并由 Instruction Analysis 路由。

## Writing Route Classification

- `factual_claim_heavy`：事实声明、技术解释、方案论证、SEO / 非虚构文章占主导时，路由到 `writer-system` Factual Writing Engine。
- 旧技术写作入口名称：仅作为 legacy alias 识别旧入口措辞。检测到该别名时，提示事实类写作已迁移到 `writer-system` / `Factual Writing Engine`，并转换为 writer-system request；它不是 discoverable skill，旧 adapter 不得加载、不得恢复目录、不得作为 fallback 执行。精确旧名称记录在 legacy migration doc，避免 routing matrix 把它解析为注册 skill。
- `fiction_heavy`：虚构叙事、人物、剧情、章节、世界观和连载一致性占主导时，不再路由到本仓库 skill；需要外部 Fiction Engine 或明确 blocked / needs_user_decision。
- `mixed`：事实论证和虚构叙事都不可忽略时，必须先询问边界或拆成事实写作 slice 与外部 fiction / blocked decision；不得在同一个写作 slice 内同时启用 Factual Writing Engine 和虚构写作执行。

## Common Slice Rules

- All routes first create a Slice Contract through `wuyong-slice-contract`.
- One slice has exactly one `primary_goal` and one `primary_output`.
- Write slices require `allowed_files`, `no_touch`, `max_change_budget`, and `verification_command`.
- No verification means no `done`; final status is at most `unverified`.
- Budget overflow means `out_of_scope` and a new slice proposal.
- Business or product judgment means `blocked` and a user question.
- Only `done` may advance to the next slice.

## Healthcheck Route

Required:

- Slice Contract
- Healthcheck Result Matrix
- healthcheck.quick
- healthcheck.current-install
- healthcheck.full
- healthcheck.full-install
- selected_healthcheck_mode
- final_healthcheck_decision
- --include-current-install
- --check-installed
- explicit PASS only after command evidence

## Bugfix Route

Required:

- Slice Contract
- Repro / Failure Signal
- Minimal Fix
- Verification Command

Optional:

- `wuyong-diagnose-loop`
- `wuyong-tdd-slice`
- `wuyong-optimize-test`
- `wuyong-evidence-guardian`

Forbidden by default:

- broad refactor
- dependency update
- unrelated cleanup
- touching no_touch paths

## Code Analysis Route

Required:

- analysis target
- allowed read paths
- one primary output
- 分析前端代码

Possible `primary_output`:

- Code Map
- Interface Map
- Test Coverage Gap Report
- Frontend Control Map

Ultra modifier:

- 当用户显式调用 `$wuyong-habit-ultra` 时，规范化到 canonical `wuyong-habit + profile=ultra`；declared / concurrent / refill target 固定表达为 8，effective target 为 0..8。
- ultra 只影响执行强度、分片和 agent evidence；不改变 code-analysis 的只读默认边界。
- 缺少真实 `spawn_agent` evidence 时，`agent_spawn_status` 必须是 partial / blocked，不得写 satisfied。

Forbidden by default:

- code modification
- destructive command
- knowledge write

## Large Playdown Route

Required:

- plan-only first
- Playdown Pipeline with serial slice gates and parallel-first active-slice work units
- each slice has Slice Contract
- no worker without Verification Gate

Default pipeline:

1. `code-map`
2. `interface-design`
3. `vertical-slice`
4. `test-complement`
5. `closeout-proposal`

Default auto-continue:

- `auto-readonly`

Auto-continue modes:

- `manual-step`
- `auto-readonly`
- `auto-within-contract`
- `full-auto-playdown`

Rules:

- code-map may auto-continue to interface-design when `done`.
- vertical-slice requires confirmed `allowed_files`, `no_touch`, `max_change_budget`, and `verification_command`.
- plan-only 阶段只把 `wuyong-optimize-test` 记录为 `conditional-pending`；不得在未进入实现 slice 前创建测试目录或测试文件。
- formal `vertical-slice` / `test-complement` 写入阶段需要 Test Co-change Gate；行为代码改动没有测试映射、验证证据或 waiver 时不能 `done`。
- `auto-within-contract` requires explicit user authorization.
- `full-auto-playdown` requires explicit user confirmation and remains slice-by-slice.
- 当前 active slice 为大型 code-map、接口 / 数据流全局分析，或 task.json 指定 `execution_mode: ultra` / adaptive code-map parallelism profile 时，可在该 active slice 内使用 canonical `wuyong-habit` + `profile=ultra`。
- ultra 不改变 playdown cross-slice done gate、single-writer critical section 或 Verification Gate。
- 当前 active slice（current active slice）内如果可拆成 2 个以上互不冲突 work units，必须优先 materialize 并并发执行；串行任务必须写入 `serial_playdown_tasks` 和原因。
- failed / 验证失败 / blocked / unverified / out_of_scope stops the pipeline.
- closeout-proposal is proposal-only.
- no automatic commit, push, or knowledge write.

## Optional Internal Skills

Route skills are compact. Executable routes require `superpowers`、workflow admission/control、`wuyong-task-playdown`、canonical `wuyong-habit` 和 `wuyong-slice-contract`；control-only admission 不产生 runtime artifact。其他内部 skills 只有在当前 slice 产生 evidence 时才标记 `used`。

Default compact statuses:

- `conditional-pending`
- `not-applicable`

- `wuyong-code-map`: readonly code map.
- `wuyong-interface-designer`: interface contract or selected design.
- `wuyong-testcase-normalizer`: testcase / coverage gap output.
- `wuyong-frontend-business-map`: frontend adapter/modeler for `wuyong-code-map`.
- `wuyong-external-reference-intake`: external reference Source Card / Claim Map / Adoption Matrix / No-Vendor Decision.
- `wuyong-diagram-designer`: Diagram Artifact secondary route；仅在明确绘图意图下生成或修改 DiagramSpec、SVG、HTML、Mermaid/DOT 和 validation report。
- `wuyong-diagnose-loop`: diagnosis report.
- `wuyong-tdd-slice`: red / green / refactor evidence for one vertical slice.
- `wuyong-optimize-test`: Test Co-change Gate; ensure `<IMPLEMENTATION_ROOT>/test`, map behavior code changes to tests / manifest / evidence, or record `waived_by_user`.
- `wuyong-verification-orchestrator`: Verification Gate.
- `wuyong-change-impact-reviewer`: diff impact review when a diff exists.
- `wuyong-closeout-sync`: proposal-only closeout.

## Large Task Route

Default mode is plan-only. 用户确认后才允许 full execution / full-auto-playdown, and execution remains slice-by-slice.

## Takeover Route

默认动作：freeze current status, rebuild facts, and 不改代码 until a new Slice Contract and Execution Gate allow work.

## Root Layout Route

Before any root layout write, detect `README.md` and `AGENTS.md`, then ask for the smallest missing authorization.

`$wuyong-task-wizard` 激活时，任务正文上下文只能写入当前工程：`CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context`。`TASK_CONTEXT_ROOT` 仍然只是全局轻量索引和 shared-memory 摘要 root，不是任务正文上下文。若 `IMPLEMENTATION_ROOT` 未知，或 `CONTEXT_ROOT` 解析到环境变量、legacy global、`CODEX_HOME`、`TASK_CONTEXT_ROOT` 或任何非当前工程 `codex_context` 的外部路径，root layout write status 必须是 blocked / needs_user_decision。

## Delegation Decision Gate

Before every executable active slice, wizard must evaluate explicit delegation / workflow intent. Explicit `$wuyong-habit-full`, `$wuyong-habit-ultra`, `$wuyong-workflow-runtime`, `route_modifier=workflow-runtime`, workflow / dynamic workflow / 多 agent / 并行验证 intent, or a multi-deliverable task is a materialization signal.

The gate runs after Context Intelligence Preflight and active Slice Contract boundary checks. Preflight output, abstract role names, plans, longform checklists or unassigned shards are not ready work. Wizard must first materialize concrete work units, then compute dependency-aware waves and only then decide spawn / host-mediated workflow / no_spawn.

Even without explicit multi-agent wording, executable wizard routes must use the default workflow-runtime controller to materialize work units and the playdown controller to classify serial tasks. If `materializable_work_unit_count >= 2` and work units are non-conflicting, wizard must spawn / host-mediated delegate through `wuyong-habit` + foundation spawn driver, or record a Downshift Record; silent `no_spawn` is forbidden.

Strong delegation intent:

- Explicit `$wuyong-habit-full` or `$wuyong-habit-ultra`.
- Explicit `$wuyong-workflow-runtime`.
- Explicit full / ultra / workflow / dynamic workflow / verifier wave / auditor wave wording.
- `route_modifier=workflow-runtime` or `route_modifier=ultra-workflow`.

When the task can be split into at least two non-conflicting work units, wizard must list `materialized_ready_work_units` and prefer `wuyong-runtime-foundation.spawn-driver` or workflow-runtime host-mediated route. silent no_spawn is forbidden for explicit delegation / workflow intent. If the final decision is `no_spawn`, the Routing Decision Record must include non-empty `downshift_reasons`, `host_delegation_capability`, `effective_target_agent_count`, and why real delegation did not run.

Habit-ultra hard rule: when `$wuyong-habit-ultra` is requested and the active slice is executable, declared / concurrent / refill target is 8 and effective target is 0..8. Wizard must attempt real multi-agent activation by materializing semantic shard / worker / verifier / auditor work units, computing waves, and requesting spawn / host-mediated delegation when host capability is available. Any effective count below 8, any `no_spawn`, blocked/planning decision, or failed refill requires a Downshift Record. Lack of independent ready work is a downshift reason, not silent success.

Agent Pool Continuity Gate:

- Re-run before and after every worker wave.
- Re-run after worker close / cleanup.
- Re-run before entering and after leaving any Serial Critical Section.
- Re-run on resume / re-entry before claiming active agent continuity.
- Record Active Agent Pool Record with runtime ids, spawn call ids, active / completed / closed / stale work units, verifier / auditor availability and invalid evidence reasons.

Serial Critical Section Record applies to single-writer / integration / publish / shared-state update phases. During a critical section, conflicting parallel worker units stay blocked. After leaving it, if there are at least two readonly verifier / auditor units still materializable, wizard must either refill the pool or emit a Downshift Record explaining capability, conflict, policy, budget or verification bottleneck.

Verifier / Auditor Wave is a readonly evidence-gathering wave inside the current active slice. It can contribute findings only when backed by real delegation evidence and still cannot replace Verification Gate.

Role-only checklist, same-session role play, reviewer persona, empty evidence, duplicate ids or partial spawn status is not subagent evidence; real delegation evidence requires `runtime_agent_id` or `spawn_call_id`. If the host lacks real delegation, record `host_capability_required` and do not claim agent execution.

## Routing Decision Record

Default record:

- selected_route_source: instruction-analysis / explicit-optional-route / task-context-resume / removed-public-menu
- menu_status: removed
- public_menu_count: 0
- matched_intent:
- route_template:
- route_slice_template:
- route_modifier: none / workflow-runtime / bounded-loop
- requested_modifiers: []
- normalized_call:
- execution_intensity: normal / ultra
- required_route_skills: superpowers / wuyong-workflow-runtime / wuyong-task-playdown / wuyong-habit / wuyong-slice-contract
- builtin_modules:
- optional_modules:
- conditional_pending_modules:
- optional_discoverable_skills:
- optional_route_skills: compatibility field; prefer module/discoverable split above
- explicit_skill_calls:
- slice_id:
- primary_goal:
- primary_output:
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
- verifier_auditor_wave:
  - wave_status:
  - readonly_work_units:
  - independent_findings_required:
  - verification_gate_required:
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
- blocked_reason:
