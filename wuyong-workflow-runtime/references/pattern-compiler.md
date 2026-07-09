# Workflow Pattern Compiler

`workflow_pattern_compiler.py` 是 contract builder / pattern compiler。它只把 Slice Contract、generic refs 或外部 work units 编译成 Workflow Runtime Contract JSON；它不执行 workflow、不 spawn agent、不初始化 foundation、不读取或写入 raw evidence。

输出 contract 交给 `workflow_orchestrator.py validate-contract`、`plan` 或 `run-dry`。`run-dry` 仍只是 plan + worker prompt emission，不代表 workflow executed。

v0.5 / v0.6 compiler 输出还会包含：

- `finding_verification_policy`
- `evidence_ledger_required: true`
- `conflict_matrix_required: true`
- `finding_dedupe_policy`，默认 `mode=cross-work-unit` 且 `include_work_unit_id=false`

这些字段只指导 orchestrator 生成 finding index、finding-level verifier targets、evidence ledger 和 conflict matrix，不会执行 workflow。

v0.6 仍是 contract compilation，不是 automatic execution。compiler 不导出 host packet；host delegation packet、result intake manifest、workflow status 和 next-action 由 `workflow_orchestrator.py` 基于 workflow state 生成。v0.7 新增 `compile-ref-matrix-analysis`，输出通用 `ref_matrix_analysis` metadata 和 readonly ref work_units。v0.8 对 `loop-until-done-skeleton` 输出完整 `loop_policy`，供 host-mediated loop planner 使用。v0.9 的 artifact index、audit、resume packet、safe repair 和 checkpoint summary 都发生在 orchestrator state / artifact 层，不改变 compiler 的 compile-only 边界。

## v0.7 Ref Matrix Output

`compile-ref-matrix-analysis` 支持 object refs 和 list refs。输出 contract 包含：

- `ref_matrix_analysis.enabled=true`
- `repo_identity`
- normalized `refs`
- `ref_matrix_required=true`
- `history_synthesis_required=true`
- `readonly=true`
- `creates_worktree=false`
- `worktree_decision_deferred=true`

每个 ref work_unit 使用 `role=readonly-ref-analyzer`、`resource_class=readonly`，并包含 `source_ref`、`ref_id`、`ref_label`、`commit_sha`、`parent_ref`、`path_filters` 和 `cache_key_material`。compiler 不执行 git、不创建 worktree、不 spawn agents。

## v0.8 Loop Policy Output

`compile-from-slice --pattern loop-until-done-skeleton --max-iterations <n>` 输出 contract 时必须包含：

- `loop_policy.enabled=true`
- `loop_policy.max_iterations`
- `loop_policy.current_iteration=0`
- `loop_policy.stop_when`
- `loop_policy.done_when`
- `loop_policy.required_verification`
- `loop_policy.automatic_execution=false`
- `loop_policy.host_mediated_only=true`
- `loop_policy.requires_human_review_between_iterations=true`
- `loop_policy.verification_gate_required_for_done=true`
- `pattern_plan.loop_planner_supported=true`
- `pattern_plan.host_mediated_loop_only=true`

compiler 仍然只生成 contract，不初始化 foundation、不执行 loop、不 spawn agents、不创建 worktree。`execution_plan_status` 只能表示 planning / loop planning allowed，不能声明 fully executable。

## Unsupported Pattern

未登记 pattern 必须返回：

```json
{
  "status": "FAIL",
  "error_code": "unsupported_workflow_pattern"
}
```

不得临时生成新的 primitive runner 或执行 AI-generated arbitrary script。

## Patterns

### fan-out-and-synthesize

- input: active Slice Contract，通常包含多个 independent scope。
- output: 每个 scope 一个 worker work_unit，`synthesis_strategy=dedupe-filter-summarize`。
- work_unit rule: scope 来自 `allowed_files`，缺失时来自 `allowed_reads`。
- verifier policy: verifier wave 可为空；高风险 finding 后续由 orchestrator / wizard 生成 verifier wave。
- stop condition: 缺独立 scope、路径冲突、verification boundary 缺失。
- unsupported behavior: 不自动执行 worker，不自动声明完成。

### adversarial-verification

- input: active Slice Contract 或外部 work_units。
- output: worker wave 后必须包含 verifier wave skeleton。
- work_unit rule: 每个 scope 至少一个 claim worker。
- verifier policy: `finding_verification_policy=all-findings`；worker 产出的 finding 默认进入 finding-level verifier target generation，并必须挑战 false positive、evidence gap、path boundary、security risk、missing negative test、Slice Contract violation、over-budget change 和 conflict with other worker result。
- stop condition: verifier 冲突未解决、证据缺口无法补齐。
- unsupported behavior: cache result 不能替代 Verification Gate。

### generate-and-filter

- input: active Slice Contract 或外部候选生成 work_units。
- output: candidate work_units，filter 作为 verifier / synthesis 阶段处理。
- work_unit rule: 不自动写代码，只生成候选分析或计划。
- verifier policy: filter 必须说明保留 / 丢弃理由。
- stop condition: 候选不可比较或缺 evidence link。
- unsupported behavior: 不自动实施候选方案。

### tournament

- input: 多个可比较候选策略或 work_units。
- output: contestant work_units 和 judge skeleton。
- work_unit rule: 共享同一 verification hint。
- verifier policy: judge 只能使用 Slice Contract 允许的标准，并报告 tie / uncertainty。
- stop condition: 无统一 verification_command 或 judge conflict。
- unsupported behavior: 本轮只生成 tournament plan，不执行 pairwise 自动排名。

### loop-until-done-skeleton

- input: active Slice Contract，必须有 `stop_when` 或等价停止条件。
- output: 完整 `loop_policy`、`pattern_plan.loop_planner_supported=true` 和 `host_mediated_loop_only=true`。
- work_unit rule: 只生成 loop policy / planning work_unit。
- verifier policy: 每轮必须有验证证据的规则会被写入 policy；后续由 orchestrator 的 loop planner 生成 iteration ledger 和 host delegation packet。
- stop condition: `done_when` 满足、`stop_when` 触发、预算耗尽或验证失败。
- unsupported behavior: 不自动反复执行 shell / test / fix，不启动 agents，不把 loop stop 当 workflow done。

### commit-range-scan

- input: generic refs 或 commit groups。
- output: 每个 ref / commit group 一个 readonly work_unit。
- work_unit rule: `resource_class=readonly`，allowed paths 来自 `allowed_reads` / `allowed_files`。
- verifier policy: `finding_verification_policy=high-risk-only`；high-risk claim 必须保留 artifact/source link。
- stop condition: refs 为空或 readonly path boundary 缺失。
- unsupported behavior: 不创建 worktree；contract 设置 `worktree_decision_deferred=true`，后续是否用 worktree adapter 由 orchestrator / foundation / wizard route 决定。

### branch-matrix-scan

- input: branch / tag / PR refs。
- output: 每个 branch / tag / PR ref 一个 readonly work_unit。
- work_unit rule: `resource_class=readonly`，`no_touch` 强制包含 `.git`、`codex_context`、`codex_artifact`。
- verifier policy: `finding_verification_policy=high-risk-only`；可配合 foundation worktree adapter readonly-scan，但 compiler 只生成 contract。
- stop condition: refs 为空、path boundary 缺失或需要写入。
- unsupported behavior: 不创建 worktree、不 merge、不 commit、不 push。

### diagnose-fix-verify-skeleton

- input: active Slice Contract，最好包含 failure signal、allowed writes 和 verification command。
- output: diagnose / candidate fix / verify 的顺序 skeleton。
- work_unit rule: 写任务必须 gated；candidate fix 不等于 implementation。
- verifier policy: verifier 检查复现是否真实消失、是否引入回归、是否越界。
- stop condition: 缺复现、修复超预算、验证失败或需要产品判断。
- unsupported behavior: 不自动 fix，不自动执行多轮 shell / test。
