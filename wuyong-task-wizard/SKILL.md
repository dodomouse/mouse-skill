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

Slice 与 Path Boundary 必须包含 `allowed_reads`、`allowed_writes`、`allowed_files`、`no_touch`、`max_change_budget`、`verification_command`、`done_when`、`stop_when` 与 evidence requirement。进入 autonomous recovery 的 slice 还必须固定 absolute `implementation_root`、位于其内的 canonical `execution_cwd`，并在 admission 把 argv[0] 解析为 absolute executable + SHA-256。超过 `max_change_budget` 返回 `out_of_scope`。

## Policy Decision 与 Test Oracle

任何 file/shell/git/browser/context/knowledge/takeover 操作前都必须得到 Policy Decision：`allow|block|needs_user_decision`。mutation 不从“任务很大”推导授权。

行为相关写入在实现前定义 Test Oracle Contract：acceptance、edge、negative、regression 与 verification command。Test Co-change Gate 固定使用 `<IMPLEMENTATION_ROOT>/test`；无 test evidence 或明确 `waived_by_user` 时不能 fully verified。

## 外部 Method Provider 与兼容桥

通用工程方法优先委派给 Superpowers，Wuyong 只保留治理 envelope。源码仓库中的审计来源以 `../external-projects/wuyong-external-capabilities.json` 为准；安装态运行时的信任根是随 Wizard 安装的 `scripts/provider_trust.py` 固定锚点、canonical receipt 与 live rehash，不依赖 repo-only manifest 路径。运行时不得自行安装、升级或覆盖第三方 provider；缺失 provider 只由用户已授权的 mouse-skill 安装入口补装。

- brainstorming、planning、plan execution、TDD、debugging、review、verification、branch finishing 与 skill authoring 通过 `wuyong-external-capability-adapter` 生成 `MethodInvocation`；
- 可调用且身份可信时使用精确 `superpowers:*` skill，`invocation_mode=external_primary`；宿主交接不能开始时保留 lossless fallback；
- 缺失、版本不兼容或 host 不可调用时回退 Wuyong 薄桥，不伪造 provider 已调用；
- Policy Decision、Path Boundary、Test Oracle、Runtime Observation、artifact、Verification 与 Publish Package Gate 始终由 Wuyong 掌权；
- provider 输出只是 evidence input，不能扩大 Git、网络、路径、凭据或发布权限。

受 SafeNet 保护的 v1 route engine 保持兼容只读；provider-aware 路由使用 `../scripts/wuyong_method_route_bridge.py` 追加方法计划。重叠内部 module 只保留 Wuyong-specific envelope、fallback 与 evidence handoff，不再复制 Superpowers 的通用步骤。

## 自主执行与有界恢复

当用户给出最终目标并授权执行时，wizard 默认自主选择方案并连续推进，不要求逐步确认。只有 Slice/Path/Policy/Test Oracle/independent verifier 全部满足，才可由 `wuyong-workflow-runtime/scripts/autonomous_workflow_bridge.py` 附加 `managed-bounded-autonomous` recovery strategy：

- 默认最多 10 轮；same-failure 3 次或 no-progress 2 次熔断；约 30 秒输出进度；
- `automatic_execution=false` 表示 state machine 不直接执行命令；host 仍逐轮受控调度，但 `default_continue=true`，正常成功/可恢复失败无需用户逐步确认；
- crash/timeout/连接中断等未知结果先进入 `unknown_outcome` 并 verify-before-replay；非幂等副作用不自动重放；
- commit、push、publish、凭据写入、生产 mutation、安全/Policy/Path block 与需用户业务决策的失败永不自动循环；
- maker、checker、Ralph Loop 或 CLI exit 0 都无完成权限，最终仍由 Verification Gate 决定。

这里的“最多 10 轮”是状态机硬上限，不是当前仓内 producer 的可用性声明。`automatic_loop_decision.status=admitted` 只表示合同可进入状态机，`runnable_scope=contract-state-machine-only`。当前 `autonomous_host_runner.py` 只能执行只读 verification command，token/cost 写 `unavailable`，行为写入在没有受信 workspace diff provider 时 pre-exec block，因此端到端多轮执行状态为 `host_capability_required`。只有宿主绑定受信 token/cost telemetry provider；若涉及行为写入，再绑定能从真实 workspace 独立生成/验证 diff 的 provider 后，才可连续 retry 或进入 Verification Gate candidate。`verification_command` 在 admission 时规范化为单一 argv array；包含反斜杠路径的 legacy string 固定拒绝，Windows 路径必须直接使用 argv array。

显式 `$wuyong-loop-task` 保留旧 facade/reader 兼容语义；普通最终目标的内部 recovery strategy 不创建第二个 public lifecycle，也不自动激活公开 modifier。

## CLI-Anything 调试适配

仅当系统、GUI、服务或 harness 调试确实需要时 lazy-load CLI-Anything。先验证 provider identity，再由 `scripts/cli_provider_adapter.py` 与 `scripts/cli_readonly_audit_runner.py` 建立 audit challenge → handshake → quarantine/ready → structured run → postcondition handoff。新生成或新发现的目标 CLI 默认 quarantined。production 审计必须同时获得宿主提供的内核沙箱 backend 和固定 verifier identity；verifier 必须读取并机械检查 runner 写入的受控 observations 文件，而不是只回显摘要。当前仓库未提供可达的生产沙箱 backend，因此默认 `run_audit()` 在写 artifact 或执行 target 前返回 `host_capability_required` 语义并保持 quarantine；单测注入 `_run_bounded` 仅验证审计算法，不能作为运行权限。未来宿主 backend 还必须使用 argv + `shell=False`、固定 realpath/cwd/allowed paths、环境 allowlist 与 ARTIFACT_ROOT raw output，并通过 Policy 精确授权 capability receipt SHA256。共享 `scripts/wuyong_process_containment.py` 已保证 Windows Job Object / POSIX process-group 在 timeout 与正常 leader exit 后都执行整树清理，但 POSIX process group 不是阻止 `setsid()` 的 kernel sandbox，不能替代缺失的 production backend。超时按 unknown outcome 处理，退出 0 最多是 verification candidate。adapter 不在运行时生成、安装或升级 CLI。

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
- `internal-modules/wuyong-external-capability-adapter/`：需要 Superpowers 方法委派或 CLI-Anything provider identity handoff 时读取。
- `../external-projects/wuyong-external-capabilities.json`：只在 provider 检测、安装审计或兼容性判断时读取；不得把 manifest 当任意命令源。

## 交付与验证

```bash
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_forced_workflow_semantics_selftest.py
python3 scripts/run_wizard_delegation_decision_selftest.py
python3 scripts/run_task_wizard_multi_agent_refill_selftest.py
python3 scripts/run_skill_slimming_selftest.py
python3 test/test_external_method_adapter.py
python3 test/test_superpowers_bridge_contract.py
python3 test/test_superpowers_route_contract.py
python3 test/test_cli_provider_adapter.py
```
