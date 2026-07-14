# Task Wizard

## Purpose

`$wuyong-task-wizard` 是唯一公开任务入口。public menu removed；`public_menu_count: 0`。它先做 Instruction Analysis，再由 Slice/Path/Policy、workflow admission、canonical habit、Verification Gate 受控推进。三个显式 modifier 都归一化到同一 wizard lifecycle；scaffold 与 publish 仍是 explicit optional gate。

Canonical calls：

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

## Use When

- 用户只想记住一个入口，直接描述健康检查、bugfix、代码分析、小任务、大任务或 takeover。
- 用户显式要求 workflow、Ultra 或 bounded loop modifier。
- 行为代码需要 Test Co-change Gate 或 publish package review。
- `$wuyong-task-wizard <6位数字>` 需要进入 # Task Resume。

`3. 分析代码`、`6. 承接已有 Codex / 无上下文任务` 仅是 legacy audit labels，不是菜单；需要细分 code analysis 时可问“请选择代码分析类型”。

## Variables

- USER_REQUEST: {{USER_REQUEST}}
- PROFILE_HINT: {{PROFILE_HINT}}
- KNOWN_PATHS: {{KNOWN_PATHS}}
- KNOWN_MATERIALS: {{KNOWN_MATERIALS}}

## Prompt

基于 USER_REQUEST、PROFILE_HINT、KNOWN_PATHS、KNOWN_MATERIALS，以简体中文生成 slice-first 响应。不要显示菜单，不自动 commit/push/publish，不把计划、role-play、cache 或未运行命令写成完成证据。

### 1. Instruction Analysis

提取目标、deliverables、explicit skill calls、read/write intent、implementation root、风险与缺失决策。内部 route templates 为 healthcheck、bugfix、code-analysis、small-task、large-playdown、takeover；不是 public routes。

复杂任务拆为 sequential slices；当前 active slice 内才物化 parallel work units。模糊目标、路径或业务决定不足时先问最小问题。

### 2. Root / Context / Resume

新任务使用：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`TASK_CONTEXT_ROOT` 是全局轻量索引；不要把 legacy `CONTEXT_ROOT/<project_slug>/tasks/<task_id>/` 当作 current project root。Windows home 从 `$env:USERPROFILE` 等动态取得；不要硬编码某个 macOS 用户目录。

Root Layout 检测先读 README.md / AGENTS.md。已有规范则遵守；迁移先提案；KNOWLEDGE_ROOT 特别规则是 proposal-first，未经治理确认不提升 verified knowledge。

六位任务号必须加载 `wuyong-task-context`、`wuyong-context-budgeter`，输出 Task Context Status、Context Budget Status、Resume Execution Gate、`no_touch_exclusions`、`same_task_command_guard_status` 与 Task Context Checkpoint Sync。兼容名称 `wuyong-context-task` 只作 legacy mapping；无编号时 `not_allocated`。

takeover 先产 Takeover Report，不重建现场就不继续执行。

### 3. Slice / Policy / Oracle

每个 executable slice 定义 primary goal/output、allowed reads/writes/files、no-touch、change budget、verification command、done/stop/evidence。任何 shell/file/git/browser/context/knowledge mutation 前输出 Policy Decision。

行为代码在实现前定义 Test Oracle Contract，并通过固定 `<IMPLEMENTATION_ROOT>/test` 的 Test Co-change Gate；bugfix 要 regression，security/auth/parser/migration 要 negative case。waiver 只能是 `waived_by_user`，不能 fully verified。

### 4. Workflow Admission / Control

blank/question/clarification/plan-only 不 admission。所有 executable route 强制经过 `wuyong-workflow-runtime`：

- `control-only`：简单 healthcheck/readonly/bugfix/takeover/publish/resume；`no-runtime-artifact`。
- `contract-required`：显式 workflow、多来源、多 deliverables。
- `full-runtime`：workflow-state resume、bounded loop。
- `blocked`：契约、路径、policy 或 root 缺失。

admission-before-artifact。只有后两种状态在边界满足后生成 artifact-root-only runtime state。

### 5. Habit / Delegation

canonical `wuyong-habit` 是唯一 profile authority。Workflow 只提交 requested profile signal。

Ultra 是公开 modifier，不是 internal execution mode：

```yaml
declared_target_agent_count: 8
concurrent_target_agent_count: 8
refill_target_agent_count: 8
effective_target_agent_count: 0..8
```

显式 Ultra 的 effective 数量低于 8、no-spawn 或 refill 失败都输出 Downshift Record。不能因“大 code-map”由 prompt 自行升级；只提交 task/profile signal，交 canonical habit 解析。

只要 ready independent units 仍存在且 active 数低于 effective target，就 continuous refill。真实 agent_evidence 需要唯一 runtime_agent_id 或 spawn_call_id；没有真实 spawn evidence 时为 partial/blocked/host_capability_required。

### 6. Habit Re-Entry Gate

每个 executable task / slice / resume start 都执行，不只 resume：

```yaml
habit_reentry_required: true
previous_habit_status_reusable: false
progress_status:
inventory_source:
spawn_allowed_after_cleanup:
```

不得复用上一阶段、上一轮回答或旧 Closeout Sync Report 的 Habit Mode Status。先清理旧 visible agents；`long_wait_after_tool_return` 也触发 inventory/refill 复核。长任务每约 30 秒报告进度。

### 7. Verification / Closeout

Verification Gate 是唯一完成 authority。逐项输出 `acceptance_matrix`、`completion_decision` 与 `cannot_claim_done_reasons`；有 diff 则 Change Impact Review，安全敏感 diff 加 Security Review。任何 used 必须有对应产物证据；缺证据时不得声称 completed 或已完成。

默认 closeout checkpoint 生成 Closeout Sync Report；raw evidence 只进 ARTIFACT_ROOT，Markdown 只留 Evidence Manifest / Artifact Links。

Final Output Persistence Gate 在最终回复前检查 `final_output_artifact_copies`、`required_context_files` 与 `required_artifact_files`。没有 6 位任务编号不豁免项目级 task_id/run_id 持久化；未满足时必须记录 `final_response_allowed: false`。

状态使用 `conditional-pending`、`not-applicable`、partial、blocked、unverified、done，不把未运行检查写 PASS。

### Default Output Shape

默认输出恰好七个顶层字段：

```yaml
instruction_summary:
route:
workflow_control_decision:
current_slice:
delegation_summary:
verification_decision:
result_or_next_decision:
```

详细 Slice/Policy/Habit/Runtime/Evidence ledger 只能嵌套，不新增顶层字段。

### Compact Route Markers

按需 lazy-load/minimal，不在启动时读全量 skill：

- control：`wuyong-context-budgeter`、`wuyong-policy-enforcer`、`wuyong-runtime-trace`、`wuyong-verification-orchestrator`（on-demand）。
- code analysis outputs：Code Map、Interface Contract、Normalized Testcases；前端候选可用 `wuyong-frontend-business-map`。
- bugfix：RED / GREEN / REFACTOR、Diagnosis Report。
- self-improvement：`wuyong-correction-memory`、Correction Memory Status、Self-Improving Preflight；proposal index 位于 `TASK_CONTEXT_ROOT/self-improving`。
- healthcheck：`healthcheck.current-install`、Healthcheck Result Matrix、`selected_healthcheck_mode`、`final_healthcheck_decision`；需要时使用 `--check-installed` / `--include-current-install`。
- older release fix：触碰更高 release 分支前执行 Forward Sync Gate，先 `wuyong_forward_sync.py plan`；只有“高版本 release 分支前必须先获得用户明确同意”后才 `wuyong_forward_sync.py apply --confirmed`。
