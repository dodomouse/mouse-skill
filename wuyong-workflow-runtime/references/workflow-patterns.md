# Workflow Patterns

v0.3 支持 one-pass `fan_out` + `barrier_join` + `adversarial_verify` + `synthesize` + `closeout`。v0.4 增加 `scripts/workflow_pattern_compiler.py`，把 active Slice Contract / generic refs / 外部 work_units 编译成 Workflow Runtime Contract。v0.5 将 verifier wave 提升为 finding-level verifier，并加入 finding index、evidence ledger、conflict matrix 和更严格 synthesis / closeout。v0.6 增加 host delegation packet、result intake manifest、workflow status / next-action、finding gate 和默认跨 work_unit dedupe。v0.7 增加通用 ref matrix、ref cache manifest、read-only worktree plan 和 ref history synthesis。v0.8 增加通用 host-mediated multi-wave loop planner。v0.9 增加 artifact index、workflow audit、resume packet、safe state repair 和 checkpoint summary。v1.1 增加 forced wizard workflow mode，普通 wizard route 默认进入 `managed-auto-readonly` 准备态；compiler 只输出 contract，不执行 workflow、不 spawn agents、不读取 raw evidence。

## v0.4 Pattern Compiler Output

fully supported one-pass contract compilation:

- `fan-out-and-synthesize`
- `adversarial-verification`
- `generate-and-filter`
- `commit-range-scan`
- `branch-matrix-scan`

plan / skeleton only:

- `tournament`：只生成 candidate work_units 和 judge skeleton，不执行 pairwise 自动排名。
- `loop-until-done-skeleton`：只生成 `loop_policy`，不自动多轮执行 shell / test / fix。
- `diagnose-fix-verify-skeleton`：只生成 diagnose / candidate fix / verify 顺序 skeleton，写任务必须 gated。

输出 contract 必须包含 `pattern`、`workflow_pattern_status`、`pattern_plan.primitive_sequence`、`work_units`、`serialization_waves`、`verifier_waves`、`finding_verification_policy`、`evidence_ledger_required`、`conflict_matrix_required`、`finding_dedupe_policy`、`synthesis_strategy`、`verification_gate=required` 和 `completion_decision=unverified`。没有真实 host-mediated delegation 和 Verification Gate 证据时，不得声称 workflow executed / completed。

## v0.5 Pattern Compiler Output

- fully supported one-pass 仍是 contract compilation，不是 automatic execution。
- `adversarial-verification` 默认 `finding_verification_policy=all-findings`，worker 产出的 finding 会进入 finding-level verifier target generation。
- `commit-range-scan` / `branch-matrix-scan` 默认 `finding_verification_policy=high-risk-only`、`evidence_ledger_required=true`、`worktree_decision_deferred=true`。
- `synthesize` 使用 verifier result 标记 confirmed、false_positive、conflict、insufficient_evidence 和 out_of_scope。
- confirmed finding 不等于 workflow done；workflow done 仍需要 Verification Gate pass 且 evidence_links 非空。

## v0.6 Host Bridge / Dedupe Output

- orchestrator 可从 workflow state 导出 `host_delegation_packet.json` 和 `result_intake_manifest.json`，供当前 Codex host 委派 worker / verifier 并按 ingest 命令回填结果。
- `status` / `next-action` 只报告 pending worker、pending verifier、synthesis、Verification Gate 或 closeout；它们不代表 workflow executed。
- 默认 dedupe 是跨 work_unit 的 finding-level dedupe（`cross-work-unit`）；`work_unit_id` 保留在 finding metadata 中，但不进入 key，除非 contract 设置 `finding_dedupe_policy.include_work_unit_id=true`。
- closeout 必须同时满足 finding gate `ready_for_verification` 和 Verification Gate pass with evidence，才可 `closed_done`。

## v0.7 Ref Matrix Output

- `compile-ref-matrix-analysis` 是通用 readonly ref / commit / branch matrix contract compilation，不绑定任何具体项目。
- `commit-range-scan` / `branch-matrix-scan` 会包含 `ref_matrix_analysis`，每个 ref 对应一个 `readonly-ref-analyzer` work_unit。
- `build-ref-matrix` 生成 `ref_matrix.json` / `ref_matrix.md`，Markdown 只列 ref metadata、work_unit、expected result path 和 cache key。
- `plan-ref-worktrees` 只调用 foundation worktree adapter 的 read-only plan；创建 worktree 仍需要单独 Policy Decision。
- `build-ref-cache-manifest` 只把 cache result 作为 evidence input，不能直接完成 workflow。
- `synthesize-ref-history` 生成 context-safe ref timeline / risk / coverage gap 摘要，不粘贴 raw worker result 或 raw git output。

## v0.8 Loop Planner Output

- `loop-until-done-skeleton` 输出完整 `loop_policy`，包括 `max_iterations`、`stop_when`、`done_when`、`required_verification`、`automatic_execution=false`、`host_mediated_only=true` 和 `verification_gate_required_for_done=true`。
- `initialize-loop` 创建 `loop_state.json` / `.md`，作为 iteration ledger；它不执行 shell / test / fix，不启动 agents。
- `plan-next-iteration` 生成下一轮 `iteration_plan.json` / `.md`、worker prompt paths 和 expected result paths。
- `export-loop-delegation` 生成 context-safe loop delegation packet，只列 paths、ingest commands 和 policy。
- `ingest-loop-result` 摄取 host-mediated iteration result，结果只进入 workflow artifacts，不能替代 Verification Gate。
- `evaluate-loop-iteration` 生成 iteration finding index、evidence ledger、conflict matrix 和 evaluation，决定 `continue` / `stop` / `blocked` / `unverified` / `max_iterations`。
- `synthesize-loop` 生成 context-safe loop summary；loop stop 不等于 workflow done，workflow done 仍需要 finding gate ready 和 Verification Gate evidence。

## classify-and-act

- when_to_use: 输入可先分类为明确子类型，每类有不同处理路径。
- when_not_to_use: 分类标准不清，或分类结果会改变授权边界。
- required_work_units: classifier、per-class action unit、reviewer。
- verifier_policy: verifier 抽查分类边界和 action 是否越权。
- stop_condition: 分类不确定或 action 超出 slice boundary。
- evidence_requirement: 分类依据、路径、action summary、verification hint。
- failure_status: partial 或 blocked。

## fan-out-and-synthesize

- when_to_use: 多个文件、模块、接口或测试目录可独立分析。
- when_not_to_use: 子任务共享可变状态、路径强冲突或必须串行。
- required_work_units: independent analysis units、synthesis unit、verifier unit。
- verifier_policy: verifier 检查重复、漏项、false positive 和证据缺口。
- stop_condition: 缺少独立 ready work units 或 runtime capacity。
- evidence_requirement: 每个 unit 的 scoped finding 与 artifact link。
- failure_status: no_spawn、partial 或 blocked。

## adversarial-verification

- when_to_use: finding、修复方案、接口判断或安全风险需要反证。
- when_not_to_use: 没有可验证 claim，或 verifier 只能重复 worker 结论。
- required_work_units: claim producer、independent verifier、synthesis owner。
- verifier_policy: v0.5 使用 finding-level verifier target；每个目标必须挑战 false positive、路径越界、证据不足、测试缺口、安全风险、Slice Contract 违反、超预算变化和与其他 worker result 的冲突。
- stop_condition: verifier 与 worker 冲突未解决。
- evidence_requirement: claim、counter-check、resolution、remaining risk。
- failure_status: partial。

## generate-and-filter

- when_to_use: 需要多个候选方案、测试选择、文档结构或修复策略。
- when_not_to_use: 用户已指定唯一方案，或候选会产生未授权写入。
- required_work_units: candidate generators、filter/reviewer、integration owner。
- verifier_policy: filter 必须说明保留和丢弃理由。
- stop_condition: 候选无证据或无法比较。
- evidence_requirement: candidate list、selection criteria、rejected reasons。
- failure_status: partial 或 unverified。

## tournament

- when_to_use: 多个独立策略可竞争同一目标，并可用同一验证标准比较。
- when_not_to_use: 目标不可比较，或验证成本超过 slice budget。
- required_work_units: contestants、judge/verifier、synthesis owner。
- verifier_policy: judge 不得使用未授权指标；必须报告 tie 和 uncertainty。
- stop_condition: 无统一 verification_command 或 judge conflict。
- evidence_requirement: strategy summary、score/rationale、verification evidence。
- failure_status: partial 或 blocked。

## loop-until-done

- when_to_use: 诊断、修复、验证可在当前 slice budget 内迭代。
- when_not_to_use: 缺 stop_when、无最大迭代预算或跨 slice。
- required_work_units: loop controller、iteration worker、verifier。
- verifier_policy: 每轮必须记录变化、验证和剩余风险。
- stop_condition: done_when 满足、stop_when 触发、预算耗尽或验证失败。
- evidence_requirement: iteration ledger、changed files、verification result。
- failure_status: partial、blocked 或 out_of_scope。

v0.8 compiler 对应 pattern 名为 `loop-until-done-skeleton`，输出 `loop_policy` 并支持 host-mediated loop planner。planner 只维护 iteration state、delegation packet、result intake、evaluation 和 summary；不自动执行循环中的 shell / test / fix。

v0.9 的 resume / audit / repair / checkpoint 能力适用于所有 pattern 生成后的 workflow state。它们只处理 artifact metadata、state consistency 和 context-safe continuation；recovered state 不等于 verified state，不能替代 Verification Gate。

## v1.1 Explicit Auto Pattern Execution

普通 `$wuyong-task-wizard` route 默认使用 Direct Execution，不调用 workflow pattern。显式 workflow skill、`route_modifier=workflow-runtime`、多阶段长任务、resume 或 `user_requested_auto_workflow=true` 才进入 Managed Workflow；新记录使用 `explicit-workflow-skill` 等 provider-neutral authorization source。

`managed-auto-readonly` 可通过 `auto-run` 或 project-local `workflowd run-once/tick` 推进当前 active slice 内的 read-only work_units、verifier prompts、ref matrix workers 和 loop iteration workers。没有真实 agent driver backend 时，Wizard 默认记录 `single_agent_fallback` 并由当前 owner 串行执行，不得 fake evidence 或声明 completed；只有 `real_parallel_required=true` 且无法形成或证明至少两个独立、路径无冲突、执行区间重叠的真实 assignments 时才返回 blocked，单个 Agent 不满足该条件。

`managed-auto-within-contract` 只允许在 contract 内尝试 gated write；每个写任务仍需要 allowed_files、no_touch、verification_command、Policy Decision、allowed path review 和 Verification Gate。commit / push / force push 始终 forbidden。

external-agent-driver 默认 blocked_by_default；workflow auto mode 不默认启用网络、HTTP server、browser UI、tmux worker pool、旧 Supervisor / broker / bridge 或 worktree scheduler。confirmed finding、loop stop、route packet、resume packet、checkpoint summary 和 cache result 都不等于 workflow done。

## diagnose-fix-verify-loop

- when_to_use: 有复现信号、可定位问题、允许小步修复和验证。
- when_not_to_use: 小型单文件 bugfix 不需要 workflow runtime；缺复现或写入边界时不触发。
- required_work_units: diagnosis、fix proposal、implementation、verification、reviewer。
- verifier_policy: verifier 检查复现是否真实消失、是否引入回归、是否越界。
- stop_condition: 验证失败、修复超预算、无复现证据或需要产品判断。
- evidence_requirement: failure signal、diff summary、test output link、review finding。
- failure_status: partial、blocked 或 unverified。

v0.4 compiler 对应 pattern 名为 `diagnose-fix-verify-skeleton`，只输出 diagnose / candidate fix / verify 顺序 skeleton；不得自动 fix。

## commit-range-scan

- when_to_use: commit range / ref group 需要只读分析。
- when_not_to_use: 需要写入、merge、commit、push 或读取 no-touch 路径。
- required_work_units: 每个 ref / commit group 一个 readonly work_unit。
- verifier_policy: high-risk claim 必须保留 artifact/source link。
- stop_condition: refs 为空、allowed_reads / allowed_files 缺失。
- evidence_requirement: ref、allowed paths、finding summary、artifact links。
- failure_status: partial 或 unverified。

## branch-matrix-scan

- when_to_use: branch / tag / PR ref 需要矩阵式只读分析。
- when_not_to_use: 需要创建候选 patch、自动 merge、commit 或 push。
- required_work_units: 每个 branch / tag / PR ref 一个 readonly work_unit。
- verifier_policy: 检查 ref 边界、path boundary 和 evidence gap。
- stop_condition: refs 为空、路径边界缺失或 worktree policy 未授权。
- evidence_requirement: ref matrix、finding summary、artifact links。
- failure_status: partial 或 blocked。
