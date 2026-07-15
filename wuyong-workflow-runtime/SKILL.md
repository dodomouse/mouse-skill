---
name: wuyong-workflow-runtime
description: Wizard 强制 admission/control；显式调用为公开 modifier，按需生成 active-slice runtime contract。
---

# wuyong-workflow-runtime

## Modifier 归一化与职责

`wuyong-workflow-runtime` 是公开可发现的 route modifier，也是所有 executable `wuyong-task-wizard` routes 的强制 admission/control engine。它不是 public entry，不创建独立 lifecycle，不新增菜单。

Canonical call：

```text
$wuyong-task-wizard $wuyong-workflow-runtime <task>
```

直接调用只归一化为：

```yaml
normalization_target: task-wizard+route_modifier=workflow-runtime
public_entry: false
public_modifier: true
active_slice_limit: 1
```

它负责 admission、Workflow Runtime Contract、work units/waves、state、evidence handoff 与 completion candidate；不拥有最终完成权限，也不恢复 Supervisor、broker、bridge、tmux、browser UI、HTTP server 或旧 worktree scheduler。

## 版本历史与架构叙事

当前架构、发布历史与导航统一见 `../README.md` 和 `../WUYONG_SKILL_CLUSTER.md`；活跃指令只保留当前合同。

## Workflow Admission / Control

blank startup、question、clarification 与纯 plan 不进入 admission。其余 executable route 在创建任何 workflow artifact 前必须执行 `admission-before-artifact`：

| decision | 适用条件 | 输出 |
| --- | --- | --- |
| `control-only` | healthcheck、单 scope readonly、单文件 bugfix、单源 takeover、publish、普通 task resume | 控制决策；`no-runtime-artifact` |
| `contract-required` | 显式 workflow modifier、多来源 takeover、多 deliverable/需编排 | 先建立 runtime contract |
| `full-runtime` | workflow-state resume、bounded loop、需持续 state/waves/evidence 的 active slice | 受控 runtime artifacts |
| `blocked` | Slice/Path/Policy/Oracle 缺失或路径不可写 | 禁止 runtime |

admission 输出至少含 route、reason、missing contracts、artifact permission 与 next action。control-only 仍表示 wizard 已强制使用本 engine 做控制判断，不表示绕过 workflow。

只有 `contract-required|full-runtime` 且 Slice Contract、Policy Decision、Path Boundary、execution gate 均满足，才允许创建 runtime artifacts。所有 raw runtime 输出遵守 `artifact-root-only`。

## 输入与 Runtime Contract

输入必须来自当前 active Slice Contract，不从任务规模猜测授权：

```yaml
workflow_runtime_contract:
  workflow_id:
  run_id:
  active_slice_id:
  pattern:
  allowed_reads:
  allowed_writes:
  allowed_files:
  no_touch:
  max_change_budget:
  verification_command:
  done_when:
  stop_when:
  work_units:
  dependency_edges:
  serialization_waves:
  verifier_waves:
  evidence_policy:
  artifact_policy: artifact-root-only
  requested_habit_profile:
```

work unit 至少包含 id、scope/resource class、state、depends_on、allowed/no-touch paths、risk、expected output 与 verification hint。不同 Playdown slices 不得并发；当前 active slice 内才可 parallel-first。

普通 planner unit 不能被猜成系统执行动作。只有显式 `action/target/params` 或受控 runtime-execution envelope 才可成为 executable unit。

## Habit Profile Request Handoff

workflow 只能请求，不解析 profile：

```yaml
requested_habit_profile: lite | full | ultra | auto
habit_profile_authority: wuyong-habit
resolved_habit_profile:
declared_target_agent_count:
effective_target_agent_count:
```

canonical `wuyong-habit` 是 sole authority。workflow 不固定 Ultra、不另设 floor、不创建 profile planner；它消费 resolution 结果来生成 delegation plan。

`delegation_decision_hint` 只说明显式 workflow/delegation intent、建议 materialized units、是否禁止 silent no_spawn 与是否要求 continuous refill。它不是 spawn evidence。真实 agent 必须由 spawn driver 返回 `runtime_agent_id` 或 `spawn_call_id`；host 不支持时标记 `host_capability_required` 和 Downshift Record。

## Foundation / Execution Handoff

本 skill 消费 `wuyong-runtime-foundation`：

- runtime-core：run/slice/wave/work-unit state 与 artifact routing；
- `spawn-driver`：把 ready units 转成真实 delegation request；
- agent-result-cache：保存 evidence inputs，不能替代验证；
- runner primitives：fan_out、barrier_join、adversarial_verify、tournament、bounded loop、synthesize；
- worktree-adapter：仅在明确授权、Path Boundary 与 publish/ownership gate 允许时做隔离。

项目代码根为 `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation`，raw artifact 根为 `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime`。缺 foundation 且未授权初始化时返回 `planning_required|blocked`，不得假装 runner 存在。

真实系统执行只能由受控 runtime execution adapter 接收显式 unit；workflow orchestrator 不直接执行任意 AI 生成脚本。worker 不 commit、不 push。

## Pattern 与状态不变量

支持按需编译：

- fan-out-and-synthesize、adversarial verification、generate/filter、tournament；
- commit-range / branch-matrix readonly scan；
- bounded `loop-until-done-skeleton`；
- diagnose-fix-verify skeleton。

pattern compiler 只根据 Slice Contract、refs 与 materialized work units生成 contract。ref scan 默认 read-only，cache key 绑定 commit/work-unit/prompt/relevant-file digests；cache hit只是 evidence input。

### Bounded Loop

loop 必须有 max iterations、check/stop/authority handoff、independent evaluator 与 circuit breaker；它不是无界 while loop。当前同时支持两个兼容层：

- v1 explicit facade：`$wuyong-loop-task` 继续使用旧 contract/reader 与显式 human checkpoint；
- v2 managed recovery：普通 executable final-goal route 在全部 admission gates 满足时，由 `autonomous_workflow_bridge.py` 附加策略，再由 canonical `autonomous_dispatcher.py` 持久化 admission/attempt/result/reconciliation/Verification Gate 状态。

v2 默认最多 10 轮、no-progress 2 轮熔断、same-failure 3 次熔断，`default_continue=true` 且 `automatic_execution=false`。后者表示纯 state machine 不执行命令；host 在前台逐轮调度，每轮仍受原 Slice/Path/Policy/Test Oracle/Verification 合同约束。显式更小预算可接受，超过 10 次需要新的预算决策。`admitted`/`runnable` 只描述合同状态，当前 bundled producer 的端到端状态仍是 `host_capability_required`。

state/dispatcher 进程只持 `WUYONG_AUTONOMOUS_AUTHORITY_KEY` 与 `WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY`；前台 `autonomous_host_runner.py` producer 独占 `WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY` RSA 私钥。runner 私钥出现在 state 进程即拒绝准入，两类私钥均不得进入 maker/worker/action subprocess。每次 action handoff 的 `execution_timeout_seconds` 必须由 producer 传给真实命令并在 `execution_deadline_utc` 前取消。调用者自报 token/cost/tool-call/test counts 不是证据；test result 必须来自 producer 对 actual returncode/bounded output 的 RSA receipt，signed fail/timeout 不能被 caller 的 success/pass 自报升级，Gate 的 command argv、canonical cwd、绝对 executable path/hash、returncode、timeout、status 与 receipt SHA 必须逐项绑定。`implementation_root` / `execution_cwd` 在 admission 固定，CLI `--cwd` 不能覆盖；argv[0] 解析为绝对路径且执行前后复验 SHA-256。Windows 使用受信 wrapper + kill-on-close Job Object，所有返回路径清空进程树；Job 不可建立即 fail closed。POSIX 清理独立 process group，但不把它声称为防 `setsid()` 的 kernel sandbox。当前 subprocess producer 无法测量整轮模型 token/cost，必须写 `unavailable` 并让 loop 终止为 `blocked`；它也不拥有受信 workspace diff provider，所以 behavior-write 在执行命令前阻断。不得伪记 0、签名 caller 自造 diff 或宣称完整自动循环成功。canonical `verification_command` 是一个 argv array；legacy string 仅在不含反斜杠时于 admission 一次性规范化。

- wait policy 不 sleep/poll/daemon；每约 30 秒由 host 输出进度；
- stop signal、progress delta 与 failure fingerprint 必须绑定 artifact/source evidence；
- crash/timeout 的未知副作用先进入 `unknown_outcome`，reconcile 前禁止 replay；
- commit/push/publish、credential/production mutation、Policy/Path/Security block 与业务决策不进入自动恢复；
- worker state_delta/summary、Ralph compatibility evidence 与 loop stop 都不能满足完成；
- maker+checker 通过只形成 `verification_candidate`，外部 Verification Gate 才能写 `verified_done`。

状态只写入 ARTIFACT_ROOT，使用 hash 校验与原子替换；resume 时先验证路径、Slice/Policy/Oracle/Verifier binding、attempt/idempotency、action digest/hash 与 side-effect class。Ralph Loop 只做安装身份和 compatibility evidence，当前不是 Codex/Wuyong execution backend。

### Resume / Recovery

artifact index 是 workflow 状态完整性的 source map。resume 前审计 contract hash、state transition、work-unit terminal state、result/evidence links 与 path boundary。repair 只能修复安全派生状态，不改原始 evidence；resume packet、checkpoint summary 与 repair success 都不等于完成。

## Evidence、Finding 与冲突

worker/verifier result 必须结构化且关联 work_unit、finding/evidence id、severity、confidence 与 artifact link。规则：

- role checklist、空 evidence、重复 id、未核验 summary 不算真实结果；
- finding 跨 unit 去重时保留 provenance，不静默丢失冲突；
- blocker/critical finding 必须经独立 verifier；
- conflict matrix 未解决时不能产出 completed candidate；
- raw logs/credentials 不进入 prompts、Markdown 或 final report；
- chrome/browser intake 只允许 redacted metadata、observation 与 artifact links，禁止 raw cookie/token/password/header/storage values。

## Synthesis 与 Verification Boundary

synthesis 只能汇总已摄取、可追溯的 worker/verifier evidence，并明确 accepted/rejected/conflicted/gaps。workflow closeout 最多给：

```yaml
completion_candidate: completed | partial | blocked | unverified
completion_authority: Verification Gate
verification_handoff:
residual_risks:
```

只有外部 Verification Gate 的 acceptance matrix 与真实命令/equivalent evidence 才能给最终完成结论。workflow 自身、cache、route packet、worker result、loop stop signal 与 checkpoint 都无权声明 done。

## 工具职责与按需读取

- `workflow_wizard_bridge.py`：admit/classify/recommend/route packet；不执行任务。
- `autonomous_dispatcher.py`：canonical Wizard-to-runtime 前台 dispatcher；持久化 bound state 并生成 host next action，但不执行 host action。
- `autonomous_workflow_bridge.py`：在 v1 route 决策后附加 v2 autonomous recovery；不削弱 v1 block。
- `autonomous_loop.py`：纯 admission/state/circuit/reconcile/persistence 状态机；不执行命令。
- `workflow_pattern_compiler.py`：从受控输入编译 contract。
- `workflow_orchestrator.py`：验证 contract、维护 state/evidence、导出/摄取 packets、生成 candidate。
- `workflowd.py` / `auto_agent_driver.py`：仅作为 project-local gated helper；默认不后台、不自动 agent，没有 backend 时返回 host capability required。

详细 schema/命令只在需要时读取：

- `references/runtime-contract.md`
- `references/wizard-integration.md`
- `references/pattern-compiler.md`
- `references/workflow-patterns.md`
- `references/autonomous-recovery-v2.md`：final-goal 自动恢复、熔断、unknown-outcome 或 resume 时读取。
- `references/runner-contract.md`

## 禁止行为

- 不绕过 wizard lifecycle、admission、Slice/Path/Policy/Verification Gate。
- 不在 control-only 生成 runtime artifact。
- 不跨 slices 并发，不伪造 agent/evidence，不从普通 planner unit 猜 action。
- 不自动启动后台服务、agent、worktree、commit、push、PR 或 publish。
- 不将 Context Root 当 raw artifact root，不写 skill source/.git/工程源码作为 runtime output。
- 不把 partial、blocked、unverified 或 worker self-assessment写成 pass。

## 交付与验证

```bash
python3 scripts/run_forced_workflow_semantics_selftest.py
python3 scripts/run_workflow_runtime_selftest.py
python3 scripts/run_workflow_runtime_release_readiness.py
python3 scripts/run_wizard_delegation_decision_selftest.py
python3 scripts/run_skill_slimming_selftest.py
python3 test/test_autonomous_loop_runtime.py
python3 test/test_autonomous_workflow_bridge.py
python3 test/test_autonomous_dispatcher.py
```
