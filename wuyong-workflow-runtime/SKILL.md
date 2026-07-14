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

loop 必须有 max iterations、check/stop/wait/authority handoff、independent evaluator 与 human checkpoint。它不是 autonomous while loop：

- wait policy 只计划，不 sleep/poll/daemon；
- stop signal 必须有 artifact/source evidence；
- worker state_delta/summary 不能满足 stop；
- 每轮 result 进入 verifier 和 Verification Gate 后才可继续或收口。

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
- `workflow_pattern_compiler.py`：从受控输入编译 contract。
- `workflow_orchestrator.py`：验证 contract、维护 state/evidence、导出/摄取 packets、生成 candidate。
- `workflowd.py` / `auto_agent_driver.py`：仅作为 project-local gated helper；默认不后台、不自动 agent，没有 backend 时返回 host capability required。

详细 schema/命令只在需要时读取：

- `references/runtime-contract.md`
- `references/wizard-integration.md`
- `references/pattern-compiler.md`
- `references/workflow-patterns.md`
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
```
