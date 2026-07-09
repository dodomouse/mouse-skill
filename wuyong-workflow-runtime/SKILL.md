---
name: wuyong-workflow-runtime
description: 动态工作流编排 facade：在当前 active slice 内生成 Workflow Runtime Contract，并消费 wuyong-runtime-foundation 的 runtime core、spawn driver、cache 和 runner primitives。
---

# wuyong-workflow-runtime

## 定位

- wuyong-workflow-runtime 是显式 advanced orchestration skill，也是 wuyong-task-wizard executable route 的 required global controller。
- 它不是新的公开菜单项；wizard 仍通过 Instruction Analysis 进入，不显示固定菜单。
- 它不是 Supervisor / broker / bridge / worktree / tmux / browser control plane。
- 它不是普通 fan-out 多 agents。
- 它固定的是任务专属 workflow harness：计划、work units、waves、verifiers、stop conditions、evidence lifecycle、verification gate。
- wuyong-workflow-runtime 不再拥有独立底层 runner。
- 底层 runtime core、spawn driver、worktree adapter、agent result cache 和 runner primitives 统一来自 `wuyong-runtime-foundation`。
- v0.3 新增 deterministic workflow orchestration helper：`scripts/workflow_orchestrator.py`。它不是底层 runner，只负责 contract validation、调用 foundation CLI、生成 workflow state、prompt packets、verifier wave、synthesis 和 closeout。
- repo-managed skill 源码目录只负责声明 workflow orchestration 规则、触发条件、Workflow Runtime Contract、workflow patterns 和 closeout 约束。
- v0.4 新增 `scripts/workflow_pattern_compiler.py`：从 Slice Contract / refs / work_units 编译 Workflow Runtime Contract，再交给 `workflow_orchestrator.py`。
- v0.5 新增 finding-level verification、evidence ledger、conflict matrix、finding dedupe 和更严格的 synthesis / closeout 决策。
- v0.6 新增 Host-Mediated Execution Bridge：导出 host delegation packet、result intake manifest、workflow status / next-action，并加固 finding gate 与默认跨 work_unit dedupe policy。
- v0.6.1 是 stabilization：修复 v0.6 CLI exit status / host bridge artifact 稳定性，并让 host delegation packet 与 result intake manifest 同时生成 context-safe JSON / Markdown。
- v0.7 新增通用 readonly ref / commit / branch matrix workflow：compiler 生成 `ref_matrix_analysis` contract metadata，orchestrator 生成 ref matrix、ref cache manifest、read-only worktree plan 和 ref history synthesis。它不绑定任何具体项目名。
- v0.7.1 是 stabilization：稳定通用 ref workflow CLI success status，并让 ref cache manifest 通过 foundation CLI 执行 cache lookup；cache hit 仍只是 evidence input，不能替代 Verification Gate。
- v0.8 新增通用 host-mediated Multi-Wave Loop Planner：把 `loop-until-done-skeleton` 升级为可暂停、可审查、evidence-gated 的多轮计划状态机；它不执行 shell / test / fix，不 spawn agents，不创建 worktree。
- v0.9 新增 Workflow State Integrity / Resume / Recovery / Artifact Index：为长任务、loop、多 worker / verifier 和多 artifact workflow 提供 artifact index、audit、resume packet、safe repair 和 checkpoint summary；resume / repair / checkpoint 都不等于 Verification Gate。
- v1.0 新增 Wizard Route UX Bridge：`scripts/workflow_wizard_bridge.py` 为 task-wizard 在当前 active slice 内生成 route decision、pattern recommendation、compile/run-dry/resume plan 和 context-safe wizard route packet；它不执行 workflow、不启动 agents、不初始化 foundation，除非 Policy Decision、Slice Contract 和 execution gate 允许。
- v1.0.1 stabilization 保持 skill version 1.0，只加固 wizard bridge：`compile-from-wizard --run-dry` 先 preflight foundation code root；route packet 可记录 provided refs / work_units / max_iterations 但不嵌入原文；`branch_inference_status` 解释 route template 来源。
- v1.0 final hardening 继续保持 skill version 1.0：route packet / workflow contract 输出默认必须位于 runtime artifact root；显式 override 仍不能写 `codex_context`、`.git`、skill source 或 repo source paths；route id 纳入输入哈希避免碰撞；`wizard_next_action_record` 成为 wizard-facing 稳定字段；compiler / orchestrator / bridge CLI 与 metadata 一起检查；`scripts/run_workflow_runtime_release_readiness.py` 提供 release readiness 自检。
- v1.1 新增 Forced Wizard Workflow Mode：普通 `$wuyong-task-wizard` instruction-analysis route 默认进入 `managed-auto-readonly` 准备态，`workflow_auto_authorization_source=wizard-forced-workflow-runtime`，`auto_background_runtime=false`，`auto_agent_execution=false`；它会强制生成 workflow route control / route packet / compile 或 run-dry 准备建议，但不默认后台、不默认真实 agent、不默认越权写入。
- v1.1 新增 project-local `scripts/workflowd.py` 和 `scripts/auto_agent_driver.py`：workflowd 只推进当前 implementation root 的 workflow state machine，不提供 HTTP server、browser UI、tmux worker pool 或旧 Supervisor / broker / bridge；auto agent driver 没有真实 backend 时返回 `host_capability_required`，不得伪造 evidence。
- v1.2 新增 Runtime Execution Skill Layer hook：compiler 在 `after_decompose` 记录 `wuyong-runtime-execution` 元数据，orchestrator 只校验和持久化执行层状态。真实系统执行必须由 `wuyong-runtime-execution` 调用 `aiskill.runtime_bridge.execute(work_unit)` 完成；workflow-runtime 继续只负责编排、状态、evidence handoff 和 Verification Gate。
- v1.2 contract hardening：`work_units` / `planner_work_units` 是 workflow planner 和 delegation units；`executable_work_units` 是显式 `action` / `target` / `params` runtime units。compiler 只从显式字段或嵌套 `runtime_execution` 物化 executable units，不从普通 planner unit 猜测执行动作。
- v1.3 loop contract hardening：新增 first-class bounded loop policy / iteration contract / iteration result / loop event schema，把 check、stop、wait、authority 四个 handoff 点显式落入 workflow-runtime。loop 是有界 evidence-gated workflow state machine，不是 autonomous while loop；wait policy 只生成计划，不 sleep、不 poll、不运行 daemon、不调用外部系统；worker result 不是 completion；stop_signal 只是 advisory，必须有 artifact/source evidence 并由 evaluator / Verification Gate 接续判断，普通 state_delta summary 不能满足 stop evidence。
- workflow 如需消费 `wuyong-chrome-access`，只能通过显式 chrome access contract、artifact links、redacted credential metadata、page observation、redacted visible-text summary 和 download manifest；不得把 raw cookie/token、password、authorization header、localStorage/sessionStorage raw values 放入 workflow prompt、worker result 或 final report。v0.2 chrome-access artifact root guard 和 worker credential sanitizer 必须保持启用。

## 优先入口

- foundation skill：`wuyong-runtime-foundation`
- foundation code root：`<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/`
- foundation CLI：`<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py`
- foundation artifact root：`<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/`
- workflow-specific artifacts：`<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/`
- 默认 driver：`host-mediated`
- 显式 auto workflow 默认 driver：`auto-host-readonly`
- blocked driver：`external-agent-driver-gated`

`IMPLEMENTATION_ROOT` 必须来自当前项目的 Root Layout Detection / task-wizard runtime root resolution。默认推导为当前业务工程根目录；不得把 skill 源码仓库本身误当成业务工程，除非当前任务目标就是维护该 skill 源码仓库。

如果 project-local foundation code root 不存在：

- 已授权初始化时，调用 `wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/init_project_runtime.py`。
- 未授权写入 `codex_context` 时，输出 `planning_required` / `blocked`，不得假装 foundation runner 存在。

## Foundation Consumption

wuyong-workflow-runtime 消费：

- runtime core：分配 run/slice/wave/work_unit 状态和 artifact 路由。
- spawn driver：把 materialized work units 转成 spawn requests 和 prompt packets。
- agent result cache：复用 worker / verifier 结构化结果，但 cache 不能替代 Verification Gate。
- runner primitives：fan_out、barrier_join、adversarial_verify、tournament、loop_until_done、synthesize、closeout。
- worktree adapter：只在 workflow 需要 branch / commit / candidate patch 隔离且已满足授权时按需使用。

workflow-runtime 仍然拥有：

- Workflow Runtime Contract
- work_units
- verifier_waves
- synthesis policy
- closeout / partial / blocked / unverified decision
- canonical wuyong-habit + profile=ultra normalization
- after_decompose runtime execution hook metadata

workflow-runtime 不再拥有：

- workflow-specific canonical runner
- workflow-private spawn driver
- workflow-private cache
- workflow-private worktree scheduler
- workflow-private primitive engine
- system execution adapter；真实执行由 `wuyong-runtime-execution` + `aiskill.runtime_bridge.execute(work_unit)` 提供。

## 触发条件

应该触发：

- 普通 `$wuyong-task-wizard` instruction-analysis route；默认使用 `managed-auto-readonly` 准备态和 `workflow_auto_authorization_source=wizard-forced-workflow-runtime`。
- 用户显式说“使用 $wuyong-workflow-runtime”。
- 用户显式要求“动态工作流 / workflow runtime / harness / ultracode-style / 多轮并行验证 / adversarial verification / tournament / loop until done”。
- wizard 当前 active slice 是全仓 code-map、repository-wide analysis、多模块独立审计、大型接口 / 数据流分析、大型测试目录分析，且用户明确要求 ultra / workflow / 动态工作流。
- 当前 slice 已经有 allowed_reads / allowed_writes / allowed_files / no_touch / verification_command / done_when / stop_when 等足够边界，并且确实可以 materialize 成多个独立 work units。

不应触发：

- wizard blank startup。
- wizard blank startup、removed-menu compatibility input、clarification/question/plan-only。
- clarification / question / plan-only。
- 缺少 Slice Contract。
- 缺少 allowed_files / allowed_reads / no_touch / verification boundary 的写任务。
- 小型单文件 bugfix。
- publish-only / commit-only / push-only / PR-only。
- 无真实 subagent runtime 能力时，不得假装执行；应 partial 或 blocked。
- 不得跨 Playdown slices 并发；workflow runtime 只能增强当前 active slice。

## Canonical Habit Ultra 归一化

```yaml
canonical_habit_skill: wuyong-habit
habit_profile: ultra
requested_skill: wuyong-habit-ultra
activation_source: workflow-runtime
legacy_alias_used: true
adaptive_concurrency: true
baseline_target_preference: 8
continuous_refill:
  enabled: true
  maintain_until_exhausted: true
  refill_trigger_policy:
    - agent_exit
    - post_wave
    - post_cleanup
    - post_critical_section
    - resume
  target_profile: ultra
  baseline_refill_target: 8
  no_refill_requires_downshift_record: true
mode_hard_ceiling: null
static_agent_cap_enabled: false
active_slice_limit: 1
```

- `wuyong-habit-ultra` 只是 compatibility entry。
- 实际语义必须 normalize 到 `wuyong-habit + profile=ultra`。
- baseline 8 是 preference，不是无条件硬 floor。
- 合法 downshift 必须写 downshift_reasons。
- 不得复制 wuyong-habit 的 profile planner。
- profile selection、adaptive concurrency、cleanup、agent evidence lifecycle 必须引用 canonical wuyong-habit / scripts/habit_concurrency.py / scripts/habit_gate.py / scripts/habit_agent_cleanup_gate.py / scripts/habit_runtime_registry.py。
- 实际 spawn 交给 `wuyong-runtime-foundation.spawn-driver`。
- 不得跨 Playdown slices 并发；workflow runtime 只能服务当前 active slice。

## Workflow Runtime Contract

核心输出对象至少包含：

```yaml
workflow_id:
source_task_id:
source_run_id:
slice_id:
primary_goal:
primary_output:
allowed_reads: []
allowed_writes: []
allowed_files: []
no_touch: []
max_change_budget:
verification_command:
done_when:
stop_when:
runtime_mode: dynamic_workflow
workflow_execution_mode: manual | managed-auto-readonly | managed-auto-within-contract | managed-auto-gated
workflow_auto_authorization_source: wizard-instruction-analysis | explicit-workflow-skill | route_modifier-workflow-runtime | explicit-user-confirmation
auto_background_runtime: true | false
auto_agent_execution: true | false
auto_write_policy: blocked | within-contract-gated | explicit-confirmation-required
auto_commit_policy: forbidden
auto_push_policy: forbidden
foundation_skill: wuyong-runtime-foundation
foundation_components:
  - runtime-core
  - spawn-driver
  - agent-result-cache
  - runner-primitives
after_decompose_hooks:
  - runtime_execution_skill
runtime_execution_layer:
  status: disabled | planning_required | ready | executed | blocked
  skill: wuyong-runtime-execution
  hook: after_decompose
  bridge_call: aiskill.runtime_bridge.execute(work_unit)
  execution_claim: not_executed | executed
  raw_evidence_policy: artifact-root-only
canonical_habit_skill: wuyong-habit
habit_profile: ultra
requested_skill: wuyong-habit-ultra
activation_source: workflow-runtime
legacy_alias_used: true
adaptive_concurrency: true
baseline_target_preference: 8
mode_hard_ceiling: null
static_agent_cap_enabled: false
active_slice_limit: 1
execution_plan_status: allowed | blocked | planning_required
spawn_decision: spawn | no_spawn | blocked | partial
desired_target_agent_count:
effective_target_agent_count:
downshift_reasons: []
materialized_ready_work_unit_count:
planner_work_unit_count:
executable_work_unit_count:
planner_work_units: []
work_units: []
executable_work_units: []
serialization_waves: []
verifier_waves: []
finding_verification_policy:
evidence_ledger_required: true
conflict_matrix_required: true
finding_dedupe_policy:
synthesis_strategy:
evidence_schema:
artifact_policy:
verification_gate:
completion_decision: done | partial | blocked | unverified | out_of_scope
```

每个 work_unit 至少包含：

```yaml
work_unit_id:
role:
scope:
allowed_paths: []
no_touch: []
depends_on: []
risk_level:
expected_output:
verification_hint:
fresh_context_policy:
status:
```

每个 `executable_work_unit` 至少包含：

```yaml
id:              # 或 work_unit_id
work_unit_id:
planner_source_work_unit_id:
action:
target:
params: {}
execution_claim: not_executed
```

`workflow-runtime` 只物化和持久化 `executable_work_units`，不得直接执行。真正执行仍由 `wuyong-runtime-execution` 的 `aiskill.runtime_bridge.execute(work_unit)` 完成，并由 Verification Gate 独立判定完成。

## Workflow Pattern Compiler

v0.4 新增：

```bash
python3 wuyong-workflow-runtime/scripts/workflow_pattern_compiler.py <command> --format json
```

它是 compile-only contract builder：

- 从 active Slice Contract、generic refs 或外部 work_units 生成 Workflow Runtime Contract。
- 不执行 workflow。
- 不 spawn agents。
- 不初始化 foundation。
- 不读取 raw evidence。
- 不把 raw evidence 写入 `codex_context` 或 Markdown-only context。
- 编译后的 contract 交给 `workflow_orchestrator.py validate-contract` / `plan` / `run-dry`。

支持 commands：

- `list-patterns`
- `compile-from-slice`
- `compile-ref-matrix-analysis`
- `compile-from-work-units`

支持 patterns：

- `fan-out-and-synthesize`
- `adversarial-verification`
- `generate-and-filter`
- `tournament`
- `loop-until-done-skeleton`
- `commit-range-scan`
- `branch-matrix-scan`
- `diagnose-fix-verify-skeleton`

`loop-until-done-skeleton` 会生成 `loop_policy` 并可交给 v0.8 Multi-Wave Loop Planner 做 host-mediated iteration planning；它仍不自动多轮执行 shell / test / fix。`diagnose-fix-verify-skeleton` 只生成 skeleton contract。`tournament` 本轮只生成 tournament plan，不执行 pairwise 自动排名。

## Ref Matrix Workflow

v0.7 的 readonly ref matrix workflow 是通用 ref / commit / branch analysis 路线：

- `compile-ref-matrix-analysis` 接收 object 或 list 格式 refs，生成 `ref_matrix_analysis`、readonly work_units 和 cache key material。
- 每个 ref work_unit 使用 `role=readonly-ref-analyzer`、`resource_class=readonly`，强制 `no_touch` 包含 `.git`、`codex_context`、`codex_artifact`。
- compiler 不创建 worktree、不执行 git、不 spawn agents、不初始化 foundation。
- `build-ref-matrix` 生成 `ref_matrix.json` / `ref_matrix.md`，Markdown 只列 ref、work_unit、expected result path 和 cache key。
- `plan-ref-worktrees` 只调用 foundation CLI 的 `worktree plan --mode read-only`，不调用 create-readonly，不创建 worktree。
- `build-ref-cache-manifest` 通过 foundation CLI 查询 cache lookup，只列 cache key / lookup status / next action；`found`、`not_found`、`lookup_failed` 都不代表 workflow done，cache hit 只是 evidence input，不能替代 Verification Gate。
- `synthesize-ref-history` 读取 ref matrix、worker results、finding index、evidence ledger 和 conflict matrix，生成 context-safe ref history synthesis；没有真实 worker evidence 时只能是 planned / host_delegation_required / unverified。

Commit / branch / ref analysis 仍从 `wuyong-task-wizard` 的 `code-analysis` route template 进入。wizard 必须通过 workflow-runtime control 先 compile ref matrix，再 run-dry / host delegation。

## Multi-Wave Loop Planner

v0.8 的 loop planner 是通用、可暂停、可审查的多轮计划状态机：

- `compile-from-slice --pattern loop-until-done-skeleton --max-iterations <n>` 会在 contract 中写入完整 `loop_policy`。
- `initialize-loop` 生成 `loop_state.json` / `loop_state.md`，只记录 policy、iteration ledger 和 next action。
- `plan-next-iteration` 生成 `loop/<iteration_id>/iteration_plan.json`、`iteration_plan.md`、`loop_iteration_contract.json` 和 worker prompt paths。
- `plan-loop-wait` 生成 `loop_wait_plan.json` / `.md`，只计算下一次 host check / event intake 建议和 `effective_interval_seconds`；它不 sleep、不 poll、不启动 daemon、不调用外部系统。非法 wait mode、非整数或负数 interval / max wait 必须返回 `loop_wait_blocked`。
- `ingest-loop-event` 摄取 `ci_passed` / `ci_failed` / `review_comment` / `deployment_status` / `manual_signal` / `timeout` 等 host-provided event artifact，按 `event_id` 幂等写入，重复同内容返回 `loop_event_duplicate`，同 ID 不同内容返回 `loop_event_id_conflict`，更新 `wait_state.event_cursor`，但不标记 workflow done、不执行 work。`ci_passed` / `ci_failed` / `deployment_status` / `review_comment` 必须带 artifact link；`manual_signal` / `timeout` 可为空。
- `export-loop-delegation` 生成 `loop_delegation_packet.json` / `.md`，只列 prompt paths、expected result paths、`ingest-loop-result` commands 和 policy；不粘贴 prompt 全文、raw result 或 raw evidence。
- `ingest-loop-result` 只摄取 host-mediated iteration result artifact，并保持 `verified_completion=false`。
- `evaluate-loop-iteration` 生成 iteration finding index、evidence ledger、conflict matrix、stable evidence fingerprint 和 evaluation summary，用 `continue` / `stop` / `blocked` / `unverified` / `max_iterations` 表达下一步；no-progress threshold 命中时转 `operator-review`。
- `loop-status` 和 `next-action` 暴露当前 loop 等待状态，供 wizard 或 host 决定下一步。
- `synthesize-loop` 生成 context-safe `loop_summary.json` / `.md`，`completion_decision_candidate` 不会是 done。

loop planner 不自动执行 shell / test / fix，不启动 agents，不创建 worktree，不启用 external-agent-driver，不跨 Playdown slices 并发。每轮必须通过 host-mediated evidence 回填；loop stop 不等于 workflow done，最终 done 仍需要 finding gate ready 和 Verification Gate evidence。

`loop_mode=managed-auto-readonly` 目前是 contract-only mode：允许生成 wait plan、event ingest 和只读 executable_work_units 列表，但不启动后台 runner、不执行 mutating action、不 commit、不 push；任何真实执行仍必须经 `wuyong-runtime-execution` preflight 和独立 Verification Gate。
managed-auto-readonly 的 `executable_work_units` 只允许 runtime-supported readonly actions；`call_api` 缺省 method 按 GET 处理，但 POST / PUT / PATCH / DELETE 或带 `body` 的请求必须排除，`file_analysis` 只能作为 planner-only / host-mediated analysis，不能传给 runtime-execution。

## Workflow State Integrity / Resume

v0.9 增加长任务恢复和审计能力：

- `build-artifact-index` 扫描 workflow root 下的已知 artifacts，生成 `artifact_index.json` / `.md`，只列 path、kind、size 和 hash；不粘贴 raw worker / verifier result、raw evidence、logs 或 prompt body。
- `audit-workflow` 读取 workflow state、contract 和 artifact index，检查 missing artifacts、stale state refs、raw evidence in `codex_context`、`verified_completion=true`、external-agent-driver、worker commit / push 和 closeout / Verification Gate 风险。
- `export-resume-packet` 生成 `resume_packet.json` / `.md`，给 wizard / Codex host / human 一个 context-safe 继续执行说明；它不执行 workflow、不恢复 evidence、不验证结果、不代表 done。
- `repair-workflow-state --mode dry-run|apply` 只修复 state 中明显缺失但 artifact 已存在的 path refs；不伪造 worker / verifier result、不伪造 runtime_agent_id / spawn_call_id、不补 fake evidence、不改变 closeout decision。
- `export-checkpoint-summary` 生成 `checkpoint_summary.json` / `.md`，只列当前状态、counts、finding summary、conflict count、loop/ref status、next action 和 artifact links；它不替代 handoff 或 Verification Gate。

recovered state 不等于 verified state。cache result、resume packet、checkpoint summary 和 repaired state 都不能替代 Verification Gate。

## Wizard Route UX Bridge

v1.0 增加 wizard-facing bridge helper：

```bash
python3 wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py <command> --format json
```

支持：

- `classify-route`：读取 active Slice Contract 和 intent，决定 workflow route template、pattern 和 delegation decision；`selected_menu_branch` 为 `not_applicable_menu_removed`。
- `recommend-pattern`：推荐 `fan-out-and-synthesize`、`adversarial-verification`、`commit-range-scan`、`branch-matrix-scan`、`loop-until-done-skeleton` 等 pattern。
- `build-wizard-route-packet`：生成 `wizard_workflow_route_packet.json` / `.md`，只列 route recommendation、pattern、next action、commands 和 artifact paths。
- `compile-from-wizard`：在 active Slice Contract 边界完整时调用 compiler 生成 Workflow Runtime Contract；显式 `--run-dry` 时只执行 plan + prompt emission + host delegation packet，不 ingest 假结果。
- `resume-from-wizard`：调用 `audit-workflow`、`export-resume-packet` 和 `next-action`，输出 wizard-friendly resume summary。
- `prepare-auto-workflow`：在显式 auto workflow intent 下 classify / recommend / compile / run-dry，生成 auto workflow packet；除非传 `--start-background-runtime`，否则不启动 daemon。
- `start-auto-workflow`：调用 orchestrator 的 `auto-run` 或 `start-background-runtime`；没有 backend 时输出 `host_capability_required`，不伪造完成。

v1.0.1 stabilization 语义：

- `compile-from-wizard --run-dry` 在调用 orchestrator 前检查 `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py`；缺失时返回 `planning_required` / `foundation_code_root_missing`，不自动初始化 foundation。
- `build-wizard-route-packet` 可接受 provided refs / work_units / max_iterations，并只在 route packet 里记录路径和推荐命令，不粘贴 refs 或 work_units 原文。
- `branch_inference_status` 取值为 `explicit`、`inferred_from_task_kind` 或 `defaulted_unknown_to_takeover`；unknown task kind 默认到 `needs-instruction-analysis` 或 `takeover`，不代表自动 takeover 执行。
- bridge metadata / CLI consistency guard 必须检查 capability 中声明的 bridge path、commands 和 v1.0 feature markers 与实际 CLI 一致。
- v1.0 final hardening 增加 artifact root output guard：`build-wizard-route-packet --output-root` 和 `compile-from-wizard --output` 默认必须在 `--runtime-root` 下；`--allow-output-outside-runtime-root` 只能用于显式 artifact / tmp 输出，仍阻止 `codex_context`、`.git`、skill source 和 repo source paths。
- route id material 包含 slice、pattern、route recommendation、menu branch、branch inference、provided refs / work_units、max_iterations 和 intent flags，避免同一 slice 下不同输入覆盖 route packet。
- 所有 bridge command 输出 `wizard_next_action_record`，用于 wizard 稳定消费下一步动作；该 record 必须保持 `executes_workflow=false`、`spawns_agents=false`。
- release readiness 自检脚本 `scripts/run_workflow_runtime_release_readiness.py` 检查版本、public menu 隐藏、helper CLI / metadata、具体项目名 guard、`codex_context` artifact guard 和 fixture completion guard。

bridge 不新增公开菜单项，不要求用户记住内部 command，不读取 raw evidence，不把 route packet / resume packet / checkpoint summary 当 Verification Gate，也不能在没有真实 delegation evidence 时声明 workflow executed / completed。

v1.1 Delegation Decision integration:

- bridge intent 支持 `explicit_skill_calls`、`user_requested_habit_full`、`user_requested_habit_ultra`、`user_requested_workflow_runtime`、`multi_deliverable_task`、`expected_deliverables` 和 `materialized_work_units`。
- `classify-route` 看到显式 `wuyong-workflow-runtime` 时，必须输出 `delegation_decision_hint.explicit_workflow_intent=true`。
- `classify-route` 看到显式 `wuyong-habit-full` / `wuyong-habit-ultra` 时，必须输出 `delegation_decision_hint.explicit_delegation_intent=true` 和 normalized profile。
- 多 deliverable 或 expected deliverables >= 2 时，必须把 route recommendation 推向 `use-workflow`，并输出 `should_materialize_work_units=true`。
- 文档 + 图 + verification、architecture diagram + written explanation + verification、分析 + 报告 + verifier 等任务默认推荐 `fan-out-and-synthesize`；显式 verification 可升级到 `adversarial-verification`。
- 若 intent 没有传入 materialized work units，bridge 应输出 generic `suggested_work_units`，例如 facts worker、artifact worker、integration worker、verifier worker。
- workflow `suggested_work_units` / compiled `work_units` 必须同时满足 habit planner canonical contract：`work_unit_id`、`scope_key`、canonical `resource_class`、`state=ready`、`depends_on`、`allowed_paths`、`no_touch_paths`、`risk_level` 和 `verification_hint`。旧 workflow-facing 字段如 `allowed_reads` / `allowed_writes` / `dependency` 可保留，但不能替代 canonical 字段。
- 若同时存在 `implementation-worker`，`integration-worker` 和 `verifier-worker` 必须依赖它，避免 integration / verification 早于 implementation 结果。
- readonly auditor suggested units 必须使用 `resource_class=readonly`，并用 `role=independent-auditor` 保留 auditor 语义；`resource_class=review` 只用于需要串行的 final / handoff / release review。
- `build-wizard-route-packet` 必须写入 `delegation_decision_hint`、`suggested_work_units` 和 `no_spawn_requires_downshift_record=true` when explicit delegation intent。
- 显式 `$wuyong-workflow-runtime` 必须写入 `continuous_refill.enabled=true`、`maintain_until_exhausted=true`、`baseline_refill_target=8` 和 `no_refill_requires_downshift_record=true`；host delegation packet 必须说明 agent exit / post-wave / cleanup / critical-section exit / resume 后继续 refill。
- completed / failed work units 不得再次补位；verifier 和 auditor readonly units 都必须进入 refill 判断。
- `silent_no_spawn_allowed=false` 时，wizard 若不执行真实 delegation，必须输出 host capability / policy / conflict / boundary downshift record。
- role-only checklist 不能算 subagent evidence；真实 worker evidence 需要 `runtime_agent_id` 或 `spawn_call_id`。

## v1.1 Forced Wizard Workflow Mode

v1.1 auto workflow mode 在 wizard 中默认强制进入准备态：

- 普通 `$wuyong-task-wizard` instruction-analysis route 默认进入 `managed-auto-readonly` 准备态，`workflow_auto_authorization_source=wizard-forced-workflow-runtime`，`auto_background_runtime=false`，`auto_agent_execution=false`。
- 用户显式 `$wuyong-workflow-runtime`、workflow skill、`route_modifier=workflow-runtime` 或 bridge intent `user_requested_auto_workflow=true` 继续作为 strong workflow route intent，并可提升 pattern recommendation、continuous refill 和 host delegation packet 要求。
- 用户额外明确允许 within-contract 自动写时才可进入 `managed-auto-within-contract`；写任务仍必须有 allowed_files、no_touch、verification_command、Policy Decision 和 Verification Gate。
- `auto_commit_policy=forbidden`、`auto_push_policy=forbidden` 始终成立；worker 不 commit、不 push，force push 永远禁止。
- `external-agent-driver-gated` 仍 blocked by default，不能因为 auto mode 默认开启。
- 没有真实 agent execution backend 时，`auto_agent_driver.py` 和 `workflowd.py` 必须返回 `host_capability_required` / `auto_agent_driver_required`，不得把同会话 role-play、route packet、resume packet、checkpoint summary 或 cache result 当作 evidence。

`scripts/workflowd.py` 是 project-local background workflow runtime。它只写 `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/workflowd/` 下的 state / pid / lock / policy 状态，不写 raw evidence 到 `codex_context`，不创建旧 Supervisor / broker / bridge，不启动 tmux worker pool，不提供 HTTP server 或 browser UI。`run-once` 和 `tick` 适合无后台环境与 selftest。

`scripts/auto_agent_driver.py` 是自动 agent 执行适配器。`dry-run` 只返回 would-spawn 信息；`auto-host-readonly` 只允许 read-only worker/verifier prompt，缺真实 backend 时返回 `host_capability_required`；`command-template-gated` 只有显式 policy allowlisted argv template 才能执行；`external-agent-driver-gated` 默认 blocked。

## Finding-Level Verification

v0.5 将 verifier wave 从 work_unit 级提升到 finding 级；v0.6 将默认 dedupe policy 加固为跨 work_unit：

- worker result 的每个 finding 必须有 `finding_id`、`title`、`summary`、`scope`、`severity`、`confidence`、`claim_type`、`evidence_links`、`source_refs`、`affected_paths`、`requires_verifier`、`dedupe_key` 和 `status`。
- `dedupe_key` 可由 worker 提供；缺失时 `workflow_orchestrator.py` 按 `finding_dedupe_policy` 生成稳定 key。
- 默认 `finding_dedupe_policy.mode=cross-work-unit` 且 `include_work_unit_id=false`；只有 contract 显式设置 `include_work_unit_id=true` 时，`work_unit_id` 才进入 dedupe key 材料。
- `affected_paths` 超出当前 work_unit / Slice Contract allowed scope 或命中 no_touch 时，该 finding 标记 `out_of_scope`。
- `build-finding-index` 生成 `finding_index.json`，包含 finding map、dedupe groups、out_of_scope 和 insufficient_evidence 列表。
- `build-verifier-wave` 为需要 verifier 的 finding 生成独立 verifier prompt，prompt 文件按 `finding_id` 命名。

confirmed finding 只表示 finding-level 结论被 verifier 支持，不表示 workflow done。

## Evidence Ledger

v0.5 生成 `evidence_ledger.json`，把 worker、verifier 和 Verification Gate 的 artifact link / source ref 统一登记为 evidence items。ledger 只保存链接、source ref、risk level 和 `raw_payload_in_context=false`；raw worker result、raw logs、raw test output、截图或二进制 evidence 仍只能进入 `ARTIFACT_ROOT`，不得进入 `codex_context` 或 Markdown-only context。

agent result cache 可以保存结构化结果作为 evidence input，但 `verified_completion` 必须保持 false，cache result 不能替代 Verification Gate。

## Conflict Matrix

v0.5 生成 `conflict_matrix.json`，记录 verifier 对 finding 的 `conflict`、`false_positive`、`insufficient_evidence`、`blocked` 和 `out_of_scope` 判断，以及 required followup。存在未解决 conflict / blocked / high-critical insufficient evidence 时，workflow closeout 不能是 done。

## Strong Synthesis / Closeout Rules

`synthesize` 现在以 finding index、verifier results、evidence ledger 和 conflict matrix 为输入，输出：

- `finding_summary`
- `deduped_findings`
- `confirmed_findings`
- `rejected_false_positives`
- `unresolved_conflicts`
- `insufficient_evidence_claims`
- `out_of_scope_findings`
- `completion_decision_candidate`

`completion_decision_candidate` 不会因为 finding confirmed 而变成 done。workflow done 仍必须通过 Verification Gate，并且 `verification_result.status == pass` 且 `evidence_links` 非空，同时没有 unresolved conflict、out_of_scope 或 high/critical insufficient evidence。

## Worker / Verifier Result

worker result 至少包含 runtime_agent_id 或 spawn_call_id、work_unit_id、scope、role、status、one_line_result、findings 和 evidence_links。

校验规则：

- `runtime_agent_id` 或 `spawn_call_id` 至少一个必填。
- `runtime_agent_id` / `spawn_call_id` 在当前 workflow 内必须唯一。
- `work_unit_id` 必须存在于当前 run state。
- `scope` 必须在 allowed_reads / allowed_files / allowed_paths 范围内。
- `evidence_links` 只能指向 ARTIFACT_ROOT 下的文件或明确外部 source reference。
- role-only checklist 不能算 evidence。
- 空 evidence 不能让 work unit 进入 done。
- partial spawn status 不能算 active evidence。
- worker result 和 agent result cache 都不能替代 Verification Gate。

verifier 必须尝试挑战 false positive、path boundary violation、evidence gap、missing negative test、security risk、violation of Slice Contract、over-budget change 和 conflict with other worker result。

## Host-Mediated Execution Bridge

v0.6 增加 host-mediated bridge artifacts，帮助 task-wizard 或当前 Codex host 明确下一步该委派 worker、verifier、Verification Gate 还是 closeout。v0.6.1 稳定化这些 CLI 返回状态，并为 packet / manifest 生成 context-safe Markdown：

- `export-host-delegation-packet`：导出当前 pending worker / verifier prompt path、result schema、ingest command、next_action 和 host policy，同时生成 `host_delegation_packet.json` / `host_delegation_packet.md`。
- `export-result-intake-manifest`：导出 worker / verifier result 应放入的 incoming 路径、必填字段、允许 status 和 ingest 命令，同时生成 `result_intake_manifest.json` / `result_intake_manifest.md`。
- `status`：查询 workflow 当前状态、pending result 数量、finding_gate_status、artifact path 和 next_action。
- `next-action`：输出最小 next_action JSON，便于 wizard 路由。

这些命令只生成 artifact / 状态摘要，不执行 workflow、不 spawn agents、不启用 external-agent-driver、不创建 worktree，也不声明 workflow executed。Markdown 只包含 paths、commands 和 policy reminders，不粘贴 worker / verifier prompt 全文、不粘贴 raw worker output、不粘贴 raw evidence。真实 delegation 必须由当前 host 执行并产生 `runtime_agent_id` 或 `spawn_call_id` 后再通过 ingest 命令摄取。

## Closeout Finding Gate

v0.6 closeout 增加 finding gate：只有 `finding_gate_status=ready_for_verification` 且 Verification Gate `status=pass` 并带有 `evidence_links` 时，workflow 才有资格 `closed_done`。

- confirmed finding 只代表 finding-level 结论，不代表 workflow done。
- pending verifier、unverified finding、unresolved conflict、out_of_scope finding 或 high/critical insufficient evidence 都会让 finding gate 不是 ready。
- cache result 仍不能替代 Verification Gate。

## Foundation CLI Mapping

workflow-runtime 不直接调用 workflow-private runner。它通过 foundation CLI：

```bash
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py --runtime-root <ARTIFACT_ROOT>/aiskill-runtime runtime init-run --slice-contract <slice-contract.json> --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py --runtime-root <ARTIFACT_ROOT>/aiskill-runtime spawn plan --run-id <run_id> --work-units <work-units.json> --driver host-mediated --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py --runtime-root <ARTIFACT_ROOT>/aiskill-runtime spawn emit-prompts --run-id <run_id> --output-dir <ARTIFACT_ROOT>/aiskill-runtime/runs/<run_id>/prompts --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py --runtime-root <ARTIFACT_ROOT>/aiskill-runtime spawn ingest-result --run-id <run_id> --result <worker-result.json> --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py --runtime-root <ARTIFACT_ROOT>/aiskill-runtime primitive plan --contract <primitive-contract.json> --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py --runtime-root <ARTIFACT_ROOT>/aiskill-runtime cache lookup --cache-key <cache_key> --format json
```

## Workflow Orchestrator CLI

v0.3 orchestrator 继续执行 v0.4/v0.5/v0.6/v0.7/v0.8 compiler 生成的 contract。它位于：

```bash
python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py <command> --format json
```

支持：

- `validate-contract`：校验 Workflow Runtime Contract、foundation skill、canonical habit ultra、active_slice_limit、work_units 和禁止 external-agent-driver。
- `plan`：调用 foundation `runtime init-run`，创建 `<runtime_root>/runs/<run_id>/workflows/<workflow_id>/`，生成 workflow state、primitive contracts 和 primitive plans。
- `emit-worker-prompts`：生成 fresh-minimal worker prompt packets，并调用 foundation `spawn plan --driver host-mediated`。
- `export-host-delegation-packet`：导出 pending worker / verifier prompts、result schemas、ingest commands 和 next_action。
- `export-result-intake-manifest`：导出 worker / verifier result 放置路径、必填字段和 ingest 命令。
- `status` / `next-action`：查询 workflow 当前等待 worker、verifier、synthesis、Verification Gate 或 closeout。
- `ingest-worker-result`：校验 worker result，要求真实 `runtime_agent_id` 或 `spawn_call_id`，调用 foundation `spawn ingest-result` 和 `cache store`。
- `build-finding-index`：从 worker findings 生成 `finding_index.json`、dedupe groups 和 evidence status。
- `build-verifier-wave`：为 finding-level targets 生成 adversarial verifier prompts。
- `ingest-verifier-result`：校验 verifier result，写入 verifier artifacts，并可存入 cache 作为 evidence input。
- `build-evidence-ledger`：生成 `evidence_ledger.json`，只记录 artifact/source links。
- `build-conflict-matrix`：生成 `conflict_matrix.json`。
- `evaluate-finding-gate`：评估 finding gate 是否 `ready_for_verification`。
- `build-ref-matrix`：从 contract 的 `ref_matrix_analysis` 和 readonly ref work_units 生成 `ref_matrix.json` / `ref_matrix.md`。
- `plan-ref-worktrees`：通过 foundation CLI 生成 read-only worktree plan；只做 plan，不创建 worktree。
- `build-ref-cache-manifest`：生成 ref cache key manifest；cache result 不能替代 Verification Gate。
- `synthesize-ref-history`：生成 context-safe ref history synthesis，不粘贴 raw worker result 或 raw git output。
- `initialize-loop`：根据 `loop_policy` 生成 `loop_state.json` / `.md`，不启动 agents。
- `plan-next-iteration`：生成下一轮 iteration plan、iteration contract、prompt paths 和 expected result paths。
- `export-loop-delegation`：导出 context-safe loop delegation packet，只列 paths、ingest commands 和 policy。
- `ingest-loop-result`：摄取 host-mediated iteration result，保持 `verified_completion=false`。
- `evaluate-loop-iteration`：生成 iteration finding index、evidence ledger、conflict matrix 和 stop decision。
- `plan-loop-wait`：根据 `loop_state.wait_policy` 写 `loop_wait_plan.json` / `.md`；不 sleep、不启动 daemon、不外呼。
- `ingest-loop-event`：摄取 host-provided loop event，更新 wait cursor；不执行 work、不标记 done。
- `loop-status`：查询 loop status、latest decision、pending results 和 next action。
- `synthesize-loop`：生成 context-safe loop summary；不会输出 done。
- `build-artifact-index`：生成 workflow artifact index，只列 artifact metadata 和 hash。
- `audit-workflow`：检查 workflow state / artifact / policy consistency，输出 blockers、warnings 和 resume readiness。
- `export-resume-packet`：导出 context-safe resume packet，说明下一步和 artifact links。
- `repair-workflow-state`：按 dry-run / apply 模式修复安全 path refs，不伪造 evidence。
- `export-checkpoint-summary`：导出 context-safe checkpoint summary，不替代 Verification Gate。
- `synthesize`：汇总 finding / verifier / evidence / conflict 状态，输出 context-safe synthesis。
- `closeout`：按 finding gate 和 Verification Gate 结果输出最终 closeout；没有 verification evidence 或 finding gate 未 ready 时不得 `closed_done`。
- `run-dry`：执行 validate / plan / emit-worker-prompts，并导出 host delegation packet / result intake manifest；不 ingest 假结果，不声称 workflow executed；它输出 `host_delegation_required` 和 `execution_claim=not_executed`。
- `auto-run`：对 managed-auto workflow 执行一次或有限 tick，调用 workflowd `run-once`；无真实 auto backend 时返回 `host_capability_required` / `auto_agent_driver_required`。
- `start-background-runtime` / `background-runtime-status` / `stop-background-runtime`：管理 project-local workflowd；不提供 HTTP、browser、tmux 或旧控制面。

没有真实 delegation evidence 时，状态只能是 `worker_wave_ready`、`host_delegation_required`、`partial` 或 `blocked`，不得写成 completed / verified。

## Wizard Bridge CLI

v1.0 bridge 位于：

```bash
python3 wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py <command> --format json
```

它服务 `wuyong-task-wizard` 的 required workflow control UX：route classification、pattern recommendation、active slice -> Workflow Runtime Contract bridge、run-dry packet、resume packet integration，以及 v1.1 explicit auto workflow 的 prepare/start packet。v1.0 final hardening 增加 foundation preflight、artifact root output guard、route id input hash、provided inputs summary、`branch_inference_status`、`wizard_next_action_record`、helper CLI metadata guard 和 release readiness 自检。v1.1 增加 `workflow_execution_mode`、auto policies、`prepare-auto-workflow` 和 `start-auto-workflow`。`wizard_workflow_route_packet.md` 是 context-safe wizard summary，只列 path / command / policy，不粘贴 prompt、worker result 或 raw evidence。

## 标准流程

1. Read Minimal Sources：只读当前任务需要的 canonical files，不启动 agents。
2. Resolve Slice Contract：继承当前 active slice；缺关键边界时 `planning_required` 或 `blocked`。
3. Build Workflow Runtime Contract：把目标拆成 materialized work_units；抽象角色名不能算 work unit。
4. Ultra Habit Planning：normalize 到 wuyong-habit + profile=ultra，输出 serialization_waves、runnable_now、deferred_work_units、runnable_width、spawn_batch_size、effective_target_agent_count。
5. Foundation Spawn Driver：通过 wuyong-runtime-foundation 生成 spawn requests 和 prompt packets；真实 delegation 必须由当前 Codex host 执行并产生 runtime_agent_id 或 spawn_call_id evidence。
6. Adversarial Verifier Wave：对关键 finding / fix / decision 安排独立 verifier 或 reviewer。
7. Synthesis：汇总、去重、过滤 false positives；raw evidence 只保留 artifact links；冲突未解决时不能 done。
8. Verification Gate：运行 verification_command 或等价验收；无验证证据最多 unverified；验证失败则 partial / blocked。
9. Closeout：输出 workflow_id、changed files、actual changes、work units executed、agent evidence summary、verifier findings、validation commands and results、completion_decision、risks / unverified items 和 next action。

## 按需读取

- `references/runtime-contract.md`：需要生成或审查 Workflow Runtime Contract 字段时读取。
- `references/runner-contract.md`：需要检查 foundation code root、foundation CLI、driver 或 artifact policy 时读取。
- `references/workflow-patterns.md`：需要选择 classify-and-act、fan-out、adversarial verification、tournament 或 loop 模式时读取。
- `references/wizard-integration.md`：需要把 workflow runtime 接入 task-wizard active slice 或 required workflow control 时读取。
- `wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/MODULE.md`：需要 runtime core、spawn driver、worktree adapter、agent result cache 或 runner primitives 时读取。
- `templates/workflow-runtime-contract.json`：需要产出 contract 草案时读取。
- `templates/workflow-state.schema.json`：需要读取或校验 v0.3 workflow state 时读取。
- `templates/worker-prompt.md` / `templates/verifier-prompt.md`：需要解释 host-mediated prompt packets 时读取。
- `templates/synthesis-template.md` / `templates/closeout-template.md`：需要解释 context-safe synthesis / closeout 时读取。
- `templates/work-unit.json`：需要 materialize work_units 时读取。
- `templates/worker-result.json`：需要说明 worker result 结构时读取。
- `templates/verifier-result.json`：需要说明 verifier result 结构时读取。

## 禁止行为

- 不得新增 task-wizard 公开菜单项。
- 不得改变 wuyong-task-wizard 是唯一公开任务入口。
- 不得恢复 Supervisor / broker / bridge / worktree runtime scheduler。
- 不得提供 tmux、browser、HTTP server 或 OS worker control plane。
- `workflowd.py` 不是旧 Supervisor / broker / bridge，不得扩展成 HTTP server、browser UI 或 tmux worker pool。
- 不得默认启用 external-agent-driver-gated。
- 不得把 canonical runner 默认放在 workflow skill 源码目录。
- 不得再使用 workflow-specific runtime code root：`<IMPLEMENTATION_ROOT>/codex_context/wuyong-workflow-runtime/`。
- 不得把同一会话里的角色扮演、role-only checklist 或空 evidence 当作 fake subagent evidence。
- worker agents 不 commit、不 push，force push 永远禁止。
- raw logs、raw terminal output、raw worker transcript、JSON dump、截图和二进制证据不得写入 Markdown-only context。
- raw evidence 不得写入 `codex_context`。
- agent result cache 不得替代 Verification Gate。
- route packet、resume packet、checkpoint summary、confirmed finding、loop stop 和 cache result 都不得替代 Verification Gate。
- 不得跨 Playdown slices 并发。

## 交付与验证

最低验证：

```bash
bash wuyong-workflow-runtime/scripts/self-test.sh
python3 scripts/run_workflow_runtime_selftest.py
bash wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/self-test.sh
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
```
