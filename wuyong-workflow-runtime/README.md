# wuyong-workflow-runtime

## V1.5 assignment 状态合同

- ready：没有已摄取结果，也没有阻塞其再次派发的最新 assignment；仅这类 work unit 可进入 delegation packet。
- inflight：真实派发已记录，必须同时具有唯一 `assignment_id` 与 `runtime_agent_id` 或 `spawn_call_id`；同一 runtime thread 不得同时持有两个 inflight assignments。
- awaiting-result：最新 assignment 为 `inflight|completed|stale` 且结果尚未摄取；它保留在 intake manifest 中，但不会重新进入 ready。
- assignment 状态为 `inflight|completed|failed|closed|cancelled|cleaned|stale`，并由 `result_ingested` 与 `requeue_allowed` 区分已回收、等待结果和允许重排队。只有 `completed|failed|closed|cancelled|cleaned` 是 slot-release 事件；`stale` 必须先 cleanup/reattach。
- `status` / delegation packet 分别公开 `ready_work_unit_ids`、`inflight_work_unit_ids` 与 `awaiting_worker_results`。派发前先生成 assignment-bound prompt，派发成功后记录 assignment event，再刷新 packet；`assignment_id` 不能替代真实 agent identity。

## V1.5 状态事务与自动执行合同

- 以下列明的 refill-critical operations 使用与 workflow state 文件相邻的项目本地 update lock：delegation packet 导出、result intake manifest 导出、assignment event 记录，以及 worker / verifier result intake。这些操作内的 state 写入先生成同目录临时文件并完成 flush，再以原子 replace 提交；锁超时必须返回失败，不得绕过锁继续写入。
- 上述 packet / manifest export、assignment event 与 result intake 共享同一锁所有权，避免并发时把 ready、inflight 或 awaiting-result 写回旧快照。此合同只覆盖列明的 refill-critical operations，不表示 orchestrator 的所有 `save_state` 路径都已全局串行化。
- `stale` 继续占用 slot，不能直接 redispatch、摄取结果或释放；只有原 runtime identity 成功 `reattached` 后恢复为 inflight，或显式 `cleaned` 后才释放 slot 并允许按合同重排队。
- worker result 必须匹配最新 `assignment_id`、`work_unit_id` 和已绑定的真实 runtime identity。任一 assignment / agent identity 冲突都 fail closed，拒绝摄取且 workflow state、assignment ledger、result ledger 保持不变。
- `workflowd` 自动路径只消费 delegation packet 中的 assignment-bound prompt 与预生成 `assignment_id`；真实 agent result ready 后先记录 dispatched assignment，再摄取同一 assignment 的 result。packet export 非零退出或返回失败时，本轮立即失败，不得以空 packet 继续 driver、result ingest 或后续状态推进。

`wuyong-workflow-runtime` 是 repo-managed 动态工作流编排 skill，用于在当前 active slice 内生成可审查的 Workflow Runtime Contract，并把复杂任务拆成 work units、execution waves、verifier waves、synthesis 和 verification gate。

它是 explicit advanced skill，也是 task-wizard executable route 的 required workflow controller，不是 task-wizard 公开菜单项。`wuyong-task-wizard` 仍是唯一公开任务入口，且 public menu removed：`public_menu_count: 0`。

## Runtime Foundation

`wuyong-workflow-runtime` 不再拥有独立底层 runner。底层 runtime core、spawn driver、worktree adapter、agent result cache 和 runner primitives 统一来自 `wuyong-runtime-foundation`。

v0.3 增加 deterministic workflow orchestration helper；v0.4 增加 compile-only Workflow Pattern Compiler；v0.5 增加 finding-level verification、evidence ledger、conflict matrix 和更严格 synthesis / closeout；v0.6 增加 Host-Mediated Execution Bridge、workflow status / next-action、closeout finding gate 和默认跨 work_unit dedupe；v0.6.1 稳定 CLI exit status；v0.7 增加 readonly ref matrix；v0.8 增加 host-mediated loop planner；v0.9 增加 state integrity/resume；v1.0 增加 Wizard Route UX Bridge；v1.1 增加 Explicit Auto Workflow Mode；v1.3 增加 additive autonomous recovery v2；v1.4 将 runtime 收口为按需 Managed Workflow；当前 v1.5 增加 event-driven host refill contract，普通任务仍由 Direct Execution 绕过 admission：

```text
wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py
wuyong-workflow-runtime/scripts/workflow_pattern_compiler.py
wuyong-workflow-runtime/scripts/workflow_orchestrator.py
wuyong-workflow-runtime/scripts/workflowd.py
wuyong-workflow-runtime/scripts/auto_agent_driver.py
wuyong-workflow-runtime/scripts/autonomous_dispatcher.py
wuyong-workflow-runtime/scripts/autonomous_workflow_bridge.py
wuyong-workflow-runtime/scripts/autonomous_loop.py
```

compiler 从 Slice Contract / generic refs / work_units 生成 Workflow Runtime Contract。orchestrator 只消费 foundation CLI，不直接实现 spawn、cache、worktree 或 primitive engine。

```text
<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py
```

foundation artifacts 固定写入：

```text
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/
```

workflow-specific artifacts 可以位于：

```text
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/
```

raw worker results、verifier results、logs、测试输出和 raw evidence 必须写入 `codex_artifact`，不得写入 `codex_context`。

## Canonical Habit

本 skill 使用 `wuyong-habit-ultra` 作为显式 ultra 入口，但必须 normalize 为：

```yaml
canonical_habit_skill: wuyong-habit
habit_profile: ultra
requested_skill: wuyong-habit-ultra
activation_source: workflow-runtime
legacy_alias_used: true
```

`wuyong-habit-ultra` 是 compatibility entry；profile resolution、adaptive concurrency、cleanup 和 evidence lifecycle 以 canonical `wuyong-habit` 为准。

## 使用边界

- 适合：全仓 code-map、repository-wide analysis、多模块独立审计、大型接口/数据流分析、大型测试目录分析。
- 不适合：wizard blank startup、removed-menu compatibility input、clarification、plan-only、小型单文件 bugfix、publish-only。
- 无真实 subagent delegation evidence 时，只能 partial 或 blocked，不能声称 workflow 已执行。

## v0.4 / v0.5 / v0.6 / v0.7 / v0.8 / v0.9 / v1.0 / v1.1 / v1.3 / v1.4 / 当前 v1.5 用法

1. wizard required workflow control 可先用 `workflow_wizard_bridge.py classify-route` / `recommend-pattern` / `build-wizard-route-packet` 生成 context-safe route decision；public menu removed，workflow-runtime 不变成 public menu。v1.0 final hardening route packet 可记录 provided refs / work_units / max_iterations 路径摘要、`branch_inference_status` 和 `wizard_next_action_record`，但不嵌入这些输入的原文。
2. `compile-from-wizard` 或 `compile-from-slice` / `compile-ref-matrix-analysis` / `compile-from-work-units` 生成 Workflow Runtime Contract。
3. `validate-contract` 校验 contract、pattern、foundation components 和 primitive sequence。
4. `plan` 生成 workflow state 和 primitive contracts。
5. ref workflow 可选运行 `build-ref-matrix`、`plan-ref-worktrees`、`build-ref-cache-manifest`；worktree plan 只做 read-only plan，不创建 worktree；cache lookup 只产生 evidence input 状态，不能标记 workflow done。
6. `emit-worker-prompts` 生成 host-mediated worker prompt packets。
7. `export-host-delegation-packet` / `export-result-intake-manifest` 导出 ready prompts、独立的 inflight assignment、result 放置路径、schema 和 ingest 命令；host 每次真实派发后必须调用 `record-worker-assignment-event` 绑定唯一 `assignment_id`，再刷新 packet。`.json` 面向 automation / host ingest，`.md` 面向 wizard / human 审查。
8. `status` / `next-action` 查询 workflow 正在等待 worker、verifier、synthesis、Verification Gate 还是 closeout。
9. `ingest-worker-result` 摄取 worker findings；ref worker result 也通过同一命令摄取。
10. `build-finding-index` 生成 finding index / dedupe groups；默认 dedupe 是跨 work_unit，不把 `work_unit_id` 作为 key 材料，除非 contract 显式启用。
11. `build-verifier-wave` 生成 finding-level verifier prompts。
12. `ingest-verifier-result` 摄取 verifier 对 finding 的 confirmed / false_positive / insufficient_evidence / conflict / blocked / out_of_scope 结果。
13. `build-evidence-ledger` / `build-conflict-matrix` 生成 evidence ledger 和 conflict matrix。
14. `synthesize` 输出 context-safe finding-level synthesis 和 finding gate；ref workflow 可额外运行 `synthesize-ref-history` 生成 context-safe ref history synthesis。
15. loop workflow 可运行 `initialize-loop`、`plan-next-iteration`、`export-loop-delegation`、`ingest-loop-result`、`evaluate-loop-iteration`、`loop-status` 和 `synthesize-loop`；这些命令只维护 iteration state、delegation packet、intake 和 context-safe loop summary，不执行 shell / test / fix，不启动 agents。
16. 长任务或恢复场景可运行 `build-artifact-index`、`audit-workflow`、`export-resume-packet`、`repair-workflow-state --mode dry-run|apply` 和 `export-checkpoint-summary`。这些命令只生成 context-safe artifact links、state consistency report 和安全 path-ref 修复，不执行 workflow、不伪造 evidence、不代表 done。
17. `resume-from-wizard` 可把 audit / resume packet / next-action 合成 wizard-friendly resume summary；它不恢复 evidence、不验证结果、不代表 done。
18. `closeout` 只有在 finding gate `ready_for_verification`、Verification Gate pass 且 `evidence_links` 非空、无 unresolved conflict / out_of_scope / high-critical insufficient evidence 时才可 done。
19. v1.1 显式 auto workflow 只在用户选择 workflow skill、workflow-runtime route 或 wizard Instruction Analysis 判定可执行 workflow route 时启用；`prepare-auto-workflow` 生成 auto packet 并 run-dry，`start-auto-workflow` 可调用 `auto-run` 或 background runtime。
20. `workflowd.py` 是 project-local background runtime，不是旧 Supervisor / broker / bridge；没有 HTTP server、browser UI、tmux worker pool，不 commit、不 push。
21. `auto_agent_driver.py --driver auto-host-readonly` 没有真实 backend 时返回 `host_capability_required`，不得 fake evidence；`external-agent-driver-gated` 默认 blocked。
22. 当前 v1.5 只有显式 workflow/loop、多阶段长任务、持久化恢复或多个确需协调的 work units 才由 `autonomous_dispatcher.py initialize-from-wizard` 消费 route decision 并写入绑定 Slice/Policy/Oracle/Verifier 的状态；普通 Direct Execution 不进入该路径。host delegation packet 使用 event-driven slot refill：任一 agent 终态后立即重跑 continuity gate，优先 `followup_task` 复用 idle thread，再 fallback `spawn_agent`，不等待整批完成；`worker_assignments` ledger 将 ready 与 inflight 分开，并用唯一 `assignment_id` 允许线程串行复用而阻止重复派发。Python 只生成 host contract，不直接调用 collaboration tools。状态机上限 10 轮、无进展 2 轮或同因失败 3 次熔断。dispatcher 只做 admission/state/persistence/host handoff，不执行命令，不启动后台 daemon。状态 authority 与 runner telemetry authority 使用不同 host-only keys；admission 同时固定 implementation root/cwd、绝对 executable path/hash，handoff 给出 absolute cancellation deadline 和预留整树终止时间的命令 timeout。Windows Job Object 与 POSIX process group 都在正常/异常返回清理 descendants；POSIX 边界不等于防 `setsid()` 的 kernel sandbox。receipt 分开记录取消请求、进程终止与证据完成；只有截止前已请求取消的 overrun timeout 可作为 `unknown_outcome` 接纳，绝不能成为 completion candidate。usage/test counts 只接受签名 telemetry 与 canonical structured result，不接受 maker 自报。当前 bundled producer 无法提供整轮 token/cost，也不能为 behavior-write 独立生成 workspace diff，因此完整多轮执行固定 `host_capability_required`；admitted 只表示状态机合同成立。
23. 每个 attempt 绑定 action digest/hash；host result 与 reconciliation evidence 必须匹配 attempt/action。crash/timeout 的 unknown outcome 先通过 Runtime Observation reconciliation；非幂等未知副作用、Git/publish、凭据/生产 mutation、安全/Policy/Path block 均不自动 replay。maker/checker 通过仍只形成 Verification Gate candidate。

`run-dry` 仍只是 plan + worker prompt emission，不是真实 workflow executed。真实 delegation 仍由 host-mediated route 执行；没有真实 agent evidence 时不能声明 workflow executed / completed。

`loop-until-done-skeleton` 在 v0.8 可进入 host-mediated loop planner，但 loop stop 不等于 workflow done；done 仍必须经过 Verification Gate evidence。`diagnose-fix-verify-skeleton` 只生成 skeleton，不自动多轮执行 shell / test / fix。

v0.9 resume packet 只是继续执行指南；repair 只恢复已存在 artifact 的 state path reference；checkpoint summary 只用于交接。recovered state 不等于 verified state，三者都不能替代 Verification Gate。

v1.0 wizard route packet 只是 UX bridge artifact；它不执行 workflow、不启动 agents、不初始化 foundation，除非 Policy Decision、Slice Contract 和 execution gate 允许。v1.0 final hardening 中 `compile-from-wizard --run-dry` 会先检查 foundation code root；缺失时返回 `planning_required`，不会假装 run-dry 成功。route packet / workflow contract 输出默认只写 `--runtime-root` 下的 runtime artifact root；显式 override 仍不能写 `codex_context`、`.git`、skill source 或 repo source paths。unknown task kind 默认输出 `needs-instruction-analysis` 或 `takeover`，不代表自动 takeover 执行。route packet、resume packet、checkpoint summary、cache result 和 loop stop 都不能替代 Verification Gate。

V8.4 起普通 instruction-analysis route 使用 Direct Execution，不调用 workflow runtime。显式 modifier、多阶段长任务、持久化恢复或 bounded loop 才进入 Managed Workflow；新记录使用 `workflow_auto_authorization_source=explicit-workflow-skill|route_modifier-workflow-runtime|explicit-user-confirmation`。`wuyong-workflow-runtime` 不变成 public menu item；写任务仍受 Slice Contract、Policy Decision、allowed files/no-touch、verification command 和 Verification Gate 约束。

## v0.3 / v0.4 / v0.5 / v0.6 流程

1. 初始化当前项目的 `wuyong-runtime-foundation`。
2. 可选：用 `workflow_pattern_compiler.py` 编译 Workflow Runtime Contract。
3. `validate-contract` 校验 Workflow Runtime Contract。
4. `plan` 调 foundation `runtime init-run` 并生成 primitive plan。
5. `emit-worker-prompts` 生成 host-mediated worker prompt packets。
6. `export-host-delegation-packet` / `export-result-intake-manifest` 给当前 Codex host 提供 pending prompts、result schema 和 ingest 命令；v0.6.1 同时生成 context-safe Markdown 摘要，只列 path、command 和 policy，不粘贴 prompt 全文或 raw result。
7. 当前 Codex host 执行真实 delegation，并用 `record-worker-assignment-event` 回写逐次派发身份；同一 idle thread 可串行复用，但不能同时承载两个 inflight work units。
8. `ingest-worker-result` 写入 worker result，并调用 foundation cache。
9. `build-finding-index` / `build-verifier-wave` / `ingest-verifier-result` 完成 finding-level verifier wave。
10. `build-evidence-ledger` / `build-conflict-matrix` 生成证据账本和冲突矩阵。
11. `synthesize` 输出 context-safe synthesis；confirmed finding 不等于 workflow done。
12. `closeout` 依据 finding gate、Verification Gate evidence、finding summary 和 conflict matrix 决定 done / partial / blocked / unverified / out_of_scope。

## 验证

```bash
bash wuyong-workflow-runtime/scripts/self-test.sh
python3 scripts/run_workflow_runtime_selftest.py
python3 scripts/run_workflow_runtime_release_readiness.py
bash wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/self-test.sh
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 test/test_autonomous_loop_runtime.py
python3 test/test_autonomous_workflow_bridge.py
python3 test/test_autonomous_dispatcher.py
```
