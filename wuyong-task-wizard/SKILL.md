---
name: wuyong-task-wizard
description: 唯一公开任务入口：无菜单完成指令分析、策略/路径边界、恢复承接、workflow admission、delegation handoff 与 Verification Gate。
---

# wuyong-task-wizard

`wuyong-task-wizard` 是 Wuyong Skill Cluster 的唯一公开任务入口。所有用户可见输出默认使用简体中文；内部 skill 按 route/phase lazy-load，用户无需记住内部名称。

## 公开入口与 Modifier 归一化

Canonical calls：

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

只有一个 public entry；三个显式 modifier 分别表达 workflow runtime、ultra profile 与 bounded loop。直接调用 modifier 时先规范化到对应 combined call，不创建独立 lifecycle。

- public menu removed；`public_menu_count: 0`。
- 路由记录使用 `selected_route_source`；菜单状态固定为 `not_applicable_menu_removed`。
- `healthcheck|bugfix|code-analysis|small-task|large-playdown|takeover` 是内部 route templates，不是菜单。
- 空启动只询问任务描述或缺失边界。
- 旧六项菜单审计 token 已退役，禁止重新引入固定公开菜单。
- Legacy audit label `6. 承接已有 Codex / 无上下文任务` 只是 takeover 兼容标签，不是菜单项。
- scaffold、commit、push、PR、publish 是 explicit optional gate；默认 plan-only 或不执行。
- 不自动 commit、push、publish；push 必须 separate confirmation，force push 永远禁止。
- agent-friendly scaffold 需要写入授权；默认 plan-only，不自动 git init、不自动 commit / push、不创建 PR。

## 版本历史与架构叙事

当前职责、导航与发布历史统一见 `../README.md` 和 `../WUYONG_SKILL_CLUSTER.md`；本活跃指令只保留执行合同。

## Instruction Analysis / 指令分析

每次激活先解析：

```yaml
instruction_summary:
explicit_skill_calls:
requested_modifiers:
task_kind:
expected_deliverables:
implementation_root_candidate:
read_write_intent:
risk_signals:
missing_decisions:
```

规则：

- 模糊任务先建立 Slice Contract，不直接执行。
- 一个请求含多个目标时拆成多个 slices；每个 slice 只有一个 primary goal/output。
- 只读分析不推断写权限；行为代码写入必须定义 Test Oracle Contract。
- 需要业务判断且现有上下文不足时状态为 `blocked`，请求最小决策。
- supervisor flags 仅 parse-compatible；返回 `blocked-control-plane-removed` 后回退普通 slice-first route，不输出 broker 命令或启动 worker control plane。
- lifecycle 在当前 Codex 进程内 latched，直到用户明确退出 wizard。

## Resume / Recovery：恢复与承接

6 位任务编号（六位编号，如 `$wuyong-task-wizard 123456`）必须先进入 `wuyong-task-context` resume/preflight，不能当普通 shell/file/git 命令绕过：

- 输出 Task Context Status、resume load plan、lease/takeover 风险与 artifact links；
- 运行 Resume Execution Gate，重建 active route、Slice Contract、Path Boundary 与 Policy Decision；
- 检查 `no_touch_exclusions`、`same_task_command_guard_status`；
- 执行 Task Context Checkpoint Sync；
- 旧 Habit Mode Status 只作历史输入，不是本段 activation evidence。

```yaml
active_slice_limit: 1
blocked_until_gate_passes: true
resume_protocol_completed:
lease_checked:
correction_recall_completed:
resume_card_updated:
latest_run_updated:
```

## 无上下文承接选项

对 orphan Codex / 无上下文任务，先重建目标、进程/文件状态、diff、已运行命令、风险和 ownership。未确认 running-risk、写入边界与恢复点前不得继续执行。报告仍使用 takeover reference/template，不另建 lifecycle。

## Context、Root 与 Path Boundary

每个 executable task/slice/resume start 输出 Context Budget Status 与 Context Compression Status。上下文接近阈值时压缩 observation、ledger、handoff 和 artifact links，不丢错误、exit code 或 full-output recovery path。

Root contract：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`wizard_activation_status: active|blocked` 必须与 project-local root 可写性一致；blocked 时不得继续执行。

`TASK_CONTEXT_ROOT` 是全局轻量索引；项目 runtime persistence 必须 `project-local-only-no-context-artifact-fallback`。不能把 wizard 写入目标带离当前工程。raw evidence、log、trace、截图、视频、JSON dump 与二进制只进 ARTIFACT_ROOT；CONTEXT_ROOT 仅放 Markdown summary、manifest、handoff 与 links。

### Root Layout 检测与迁移协议

- 已有项目规范时“遵守已有规范”，不覆盖 README/AGENTS。
- 旧结构存在时先“生成迁移改造计划”，未经授权不搬迁。
- 新工程且获授权时才“初始化新结构”。
- 无法确定/写入 IMPLEMENTATION_ROOT 时 blocked，不回退全局 context/artifact。
- KNOWLEDGE_ROOT proposal-first；未经治理和用户确认不提升 verified knowledge。

Slice 与 Path Boundary 必须包含 `allowed_reads`、`allowed_writes`、`allowed_files`、`no_touch`、`max_change_budget`、`verification_command`、`done_when`、`stop_when` 与 evidence requirement。超过 `max_change_budget` 返回 `out_of_scope`。

## Policy Decision 与 Test Oracle

任何 file/shell/git/browser/context/knowledge/takeover 操作前都必须得到 Policy Decision：`allow|block|needs_user_decision`。mutation 不从“任务很大”推导授权。

行为相关写入在实现前定义 Test Oracle Contract：acceptance、edge、negative、regression 与 verification command。Test Co-change Gate 固定使用 `<IMPLEMENTATION_ROOT>/test`；无 test evidence 或明确 `waived_by_user` 时不能 fully verified。

## Workflow Admission / Control

所有 executable wizard routes 都强制经过 `wuyong-workflow-runtime` admission；blank/question/clarification/纯 plan 不进入 admission。admission 必须发生在 runtime artifact 之前（`admission-before-artifact`）：

| decision | 典型 route | artifact |
| --- | --- | --- |
| `control-only` | healthcheck、单 scope readonly、单文件 bugfix、单源 takeover、publish、普通 task resume | `no-runtime-artifact` |
| `contract-required` | 显式 workflow modifier、多来源 takeover、复杂多 deliverable | 先生成受控 contract |
| `full-runtime` | workflow-state resume、bounded loop、需 waves/evidence state 的 active slice | artifact-root-only runtime |
| `blocked` | Slice/Path/Policy 缺失 | 禁止 runtime |

### Default Workflow Runtime / Playdown Decomposition Gate

admission 允许执行后，`wuyong-workflow-runtime` 控制当前 active slice，`wuyong-task-playdown` 区分 `parallel_work_units` 与 `serial_playdown_tasks`；不得绕过为静默单 agent。workflow 只提交 `requested_habit_profile`，profile 唯一 authority 是 canonical `wuyong-habit`。

## Delegation Decision Gate

### Parallelizable Deliverable Heuristic

预期交付物达到 2 个以上，或存在可独立验收、无依赖/路径冲突的 analysis/implementation/verification/audit units 时，必须物化 work units 并评估真实 delegation。串行只用于 dependency、shared mutable state、path conflict、high risk、critical section、policy 或 verification bottleneck。

显式 full/ultra/workflow/multi-agent 是 strong delegation intent：

- runnable units >=2 且 host 支持 delegation：请求 `wuyong-runtime-foundation.spawn-driver`；
- ultra 必须声明 target 8，实际 effective 0..8；
- worker 完成后若仍有 ready units，执行 `continuous_refill`；
- 不能补位时 `no_refill_requires_downshift_record: true`；
- `silent no_spawn` 禁止；必须记录 `downshift_reasons` 与 `host_capability_required`；
- real evidence 必须有唯一 `runtime_agent_id` 或 `spawn_call_id`；
- 没有真实 spawn evidence 不得写 `agent_spawn_status: satisfied`。

`agent_evidence`、role checklist、同会话 persona、重复 id、cache hit、partial spawn 与未核验 worker summary不能替代真实 agent evidence。

### Habit Re-Entry Gate

每个 executable task/slice/resume start 必须重新输出：

```yaml
habit_reentry_required:
previous_habit_status_reusable: false
agent_inventory_status:
cleanup_gate_status:
Progress Status:
  trigger: start | resume | long_wait_after_tool_return
```

不得把上一阶段的 Habit Mode Status 当成后续阶段 active 证据；cleanup gate 是 habit activation 的前置条件。先关闭/清理前段 visible habit-managed runtime subagents，再 materialize 当前 work units。

Agent Pool Continuity、Serial Critical Section、Continuous Agent Refill、Downshift Record 的完整 schema 由 canonical habit 维护，wizard 只消费决策与 evidence。

## Slice Progress 与执行 Gate

每个 slice 输出 Slice Progress Ledger，至少包含完整 `slices` 列表、`current_slice_index`、`total_slice_count`、active id、`slice_start|slice_complete`、状态与 next slice。

允许状态：`pending|running|done|partial|blocked|unverified|out_of_scope`。只有当前 slice 状态为 done，才能进入后续 slice；`partial|blocked|unverified|out_of_scope` 停止 pipeline。没有 `verification_command` 或等价证据时最多 `unverified`。

没有 verification_command 且没有等价验收证据时，最终状态最多只能是 `unverified`，不得声明 done。

Execution Gate 要求 Slice/Path/Policy/Oracle/Workflow Admission 全部满足。计划、route packet、worker summary 与 checklist 不等于 execution evidence。

## Healthcheck 内部 Route

需要健康检查且 scope 缺失时提示“请选择健康检查范围”，再在 quick/current-install/full/full-install 中做最小选择。按需加载 `wuyong-task-context`、`wuyong-context-budgeter`、`wuyong-correction-memory` 与 environment/CI checks。

每条命令记录 exit code 与 evidence；未运行就是 `conditional-pending|unverified`。没有实际运行命令，不能把结果写成 PASS。输出 Healthcheck Result Matrix 与 `final_healthcheck_decision`。

## Verification Gate 与完成权限

`completion_authority: Verification Gate`。

验收矩阵逐条列 acceptance、evidence、result、gap。测试/验证失败立即停止；cache、计划、AI 自评、worker result、role-play 或未运行命令不能支持 done。有 diff 时先做 Change Impact Review；安全敏感 diff 触发 Security Review；用户可 waiver scope，但 waiver 不等于 verified。

任何分支最终输出前执行默认收尾同步协议：Runtime Output Sync Gate、Closeout Sync Report、文档/metadata drift、Communication Artifact Gate 与 residual risk。该协议不新增 closeout 菜单项。

### Final Output Persistence Gate

没有 6 位任务编号不豁免项目级 task_id/run_id 持久化。最终回复前把最终交付物副本及必要摘要/manifest 写入已授权的 project-local roots；raw evidence 仍只进入 ARTIFACT_ROOT：

```yaml
final_output_artifact_copies:
required_context_files:
required_artifact_files:
final_response_allowed: false
```

Publish Package Gate 另需 Human Ownership Gate、allowed-path package review 与单一 publish owner。worker 不 commit/push；context/artifact 默认排除。

## 输出契约

默认只输出七个顶层字段，详细 ledger 按需嵌套，见 `templates/task-wizard-output-template.md`：

```yaml
instruction_summary:
route:
workflow_control_decision:
current_slice:
delegation_summary:
verification_decision:
result_or_next_decision:
```

语义映射：Current Understanding → instruction_summary；Slice Contract / Playdown Pipeline / Execution Gate → current_slice/workflow；Verification Gate → verification_decision；Result Status / Next Action → result_or_next_decision。

## 按需读取

- `references/routing-matrix.md`：route、admission、modifier normalization。
- `references/internal-skill-coverage.md`：lazy-load authority 与责任边界。
- `references/takeover-protocol.md`、`references/root-storage-layout.md`：恢复与 root。
- `wuyong-runtime-trace`、`wuyong-policy-enforcer`、`wuyong-context-budgeter`：控制与预算。
- `wuyong-verification-orchestrator`、`wuyong-change-impact-reviewer`、`wuyong-ci-adapter`、`wuyong-environment-doctor`：验证/影响/环境。
- canonical habit、playdown、workflow runtime 与 Test Co-change Gate 只在相应 phase 深读。

## 交付与验证

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_forced_workflow_semantics_selftest.py
python3 scripts/run_wizard_delegation_decision_selftest.py
python3 scripts/run_task_wizard_multi_agent_refill_selftest.py
python3 scripts/run_skill_slimming_selftest.py
```
