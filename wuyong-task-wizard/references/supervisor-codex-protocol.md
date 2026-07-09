# Supervisor Codex Protocol

`Supervisor Codex` / `主控 Codex` 是当前 `wuyong-task-wizard` 会话中的运行期主控进程。

它不是新的公开 skill，也不是新的 task-wizard 菜单项。公开入口仍然只有 `$wuyong-task-wizard`；`-s` / `--supervisor` 是既有入口上的 activation flag，用来强制进入 Supervisor Codex + Worker Cohort 模式，不新增菜单项、不新增公开入口。

## Activation Flag

Supervisor Codex can be explicitly requested with:

- `$wuyong-task-wizard -s`
- `$wuyong-task-wizard --supervisor`
- `$wuyong-task-wizard -s <task_no>`
- `$wuyong-task-wizard <task_no> -s`
- `$wuyong-task-wizard --supervisor <task_no>`
- `$wuyong-task-wizard <task_no> --supervisor`

`-s` / `--supervisor` is a mandatory Supervisor + Worker Cohort activation flag. `-s` and `--supervisor` are equivalent. When `supervisor_requested=true`:

- The current Codex session is the active Supervisor Codex candidate.
- Solo execution is not allowed after activation gates.
- The wizard must establish, restore, or request a Worker Cohort before executing tasks.
- Supervisor must coordinate through task graph, broker assignment, worker result, reviewer decision, verification gate and closeout.
- Worker Cohort workers must be independent OS-level Codex process workers, not runtime subagents.
- Worker Cohort size is elastic. Default safe dry-run worker target is 5 role-covered workers; scale up only when the task graph has enough independent assigned tasks, and scale down / exit workers when their assigned task is done.
- Supervisor Codex must keep managing while any registered / launched worker process is still alive or any assigned worker result is still inside the configured wait window. It must not enter final validation, write final success, or stop the main control loop before live worker PIDs have exited and their `result.json` has been ingested.
- Worker processes are one-shot by default: after submitting worker result / review result and evidence metadata, the worker Codex process should exit promptly so OS resources are released.
- If independent Codex worker launch or attach is unavailable, the wizard must output manual worker launch prompts and mark `worker_spawn_status=manual-launch-required` or `blocked`.

- No `-s` / `--supervisor` means non-supervisor mode: `supervisor_requested=false`, `worker_mode_required=false`, `worker_cohort_required=false`, `supervisor_worker_mode=not-required`, and `supervisor_worker_gate_status=not-required`. The wizard must not infer or auto-upgrade to Supervisor mode from task size, 第 5 项 route, playdown, previous context, or internal decomposition. Task size may choose the ordinary wizard route, habit mode, playdown plan/full execution, or recommend restarting with `-s` / `--supervisor`; it must not force Supervisor mode.
- `-s` without task_no: enter the ordinary 7 item menu and output `Supervisor Mode Status`.
- `-s` with task_no: first run task-context resume protocol, then run Supervisor Re-Entry Gate.
- `-s` in large-task routes: Supervisor Map / Console, Broker and Worktree checks may be enabled as preflight, subject to authorization, with `large-playdown.plan-only` or `large-playdown.parallel-agent-worktree` preferred.
- `-s` in non-large routes: keep the selected route, but still require Supervisor Worker Gate; without worker readiness, continue only with plan-only, read-only scan, authorization draft, worker plan or worker launch prompts.
- Missing authorization keeps Supervisor in plan-only / read-only scan / report mode and blocks worktree creation.
- `-s` does not initialize `TASK_CONTEXT_ROOT/broker/broker.sqlite3` by itself. Supervisor Map / Console read-only preflight reports `broker_status=missing` until broker init or a metadata-write phase runs.
- The flag is not a public skill and not a menu item. It does not start worker, does not auto start worker, does not create worktree, does not commit, and does not push. It also does not start real Codex, control tmux, create PR, or bypass resume protocol, Supervisor Re-Entry Gate, Habit Mode, Correction Memory, Policy Decision, authorization, broker, worktree, Verification Gate or closeout gates.

禁止行为：

- `-s` 后直接由 Supervisor 单会话实现代码。
- `-s` 后绕过 broker 分配任务。
- `-s` 后绕过 worker result / reviewer decision。
- `-s` 后绕过 authorization / worktree / policy / verification。
- `-s` 后把 runtime subagent、Habit Mode `spawn_agent` 子 agent 或单会话角色扮演当作 Worker Cohort worker。

## Critical Absorption from Managed Agent Platforms

V5.4 absorbs managed agent platform ideas only where they strengthen a local Codex workflow. It is not a Multica clone and is not a web SaaS.

Absorbed:

- runtime registry
- task lifecycle
- heartbeat
- task assignment
- evidence collection
- reusable skill / adapter boundary
- daemon-like local process model

Not absorbed:

- SaaS hosting
- multi-user web board
- PostgreSQL / pgvector service
- OAuth
- cloud runtime
- large web app
- automatic PR creation
- automatic real Codex execution by default

Wuyong differences:

- task-context first
- habit / correction-memory first
- Markdown-only context boundary
- evidence-first closeout
- local broker and local supervisor state
- prompt-only safe worker by default
- no commit / push by default
- user-controlled transition from plan-only to execution

## Worker Cohort Runtime Boundary

Supervisor mode Worker Cohort is a process boundary, not a delegation label. A valid worker is an independent OS-level Codex process or an already running independent Codex registered through bridge / broker.

Hard rules:

- `spawn_agent` evidence cannot satisfy Worker Cohort Status.
- `spawn_agent` evidence cannot increase `registered_worker_count`.
- `spawn_agent` must not be used as `worker_launch_method` for Supervisor workers.
- Habit Mode sub-agents are separate startup helpers and never count as Supervisor workers.
- Do not use runtime subagent as Supervisor worker.
- Allowed worker launch methods are `codex-exec-background`, `manual-codex-window`, `bridge-room`, or `not-available`.
- `codex-exec-background` launch evidence must record PID, log path, and final output path.
- Missing PID / log path / final output path keeps `worker_spawn_status=partial` or `blocked` for `codex-exec-background`.
- If only runtime subagent delegation is available, set `worker_cohort_status=manual-launch-required` or `blocked` and output worker launch prompts.
- Default safe dry-run worker count is 5 so the local MVP can cover planning, investigation, implementation, verification and docs/evidence. Six or more independent worker processes are allowed only when task decomposition justifies them.
- Worker exit policy is `one-shot-exit-after-result`: workers submit result / review result, mark status completed, and exit unless explicitly assigned another task.

## What Supervisor Codex Does

Supervisor Codex 负责：

- intake：确认目标、范围、授权、allowed paths、no-touch paths 和验收条件。
- plan-only：先生成计划，不越权写文件。
- task graph：调用 playdown 生成 task graph、waves、gate、recovery。
- read-only repo scan：缺少写授权时只做 scan / report。
- repo authorization：检查 authorization、branch policy、validation commands 和 readiness。
- broker init：初始化 L1 broker state。
- agent registry：登记 worker / reviewer / verifier agent。
- task assignment：把可并行任务分配给 agent。
- worktree binding：把 task_id 绑定到授权 worktree / branch / validation。
- review gate：安排 reviewer 并收集 accepted / rejected / blocked decision。
- verification gate：汇总 validation / review / acceptance evidence。
- closeout：输出 closeout、risk、unverified 和下一轮调度建议。

## What Supervisor Codex Does Not Do

Supervisor Codex 不做以下事情：

- 不是 worker，不替 worker 写所有代码。
- 不在 `-s` 后退化为单会话直接执行。
- 不把 runtime subagent / `spawn_agent` 当成 Supervisor worker。
- 不自动操控 worker 终端。
- 不自动启动真实 Codex。
- 不操控 tmux。
- 不绕过 broker。
- 不绕过 worktree authorization。
- 不自动 commit。
- 不自动 push。
- 不创建真实 PR。
- 不把 partial / blocked / unverified 写成 pass。

## Supervisor Mode Status

`Task Wizard Output` 必须包含：

```yaml
Supervisor Mode Status:
  supervisor_requested: true | false
  activation_flag: "-s" | "--supervisor" | none
  supervisor_role: "active-supervisor" | "not-requested" | "blocked" | "resume-required" | "plan-only"
  supervisor_worker_mode: "mandatory" | "not-required"
  solo_execution_allowed: false
  task_no: "<6-digit>" | none
  resume_required: true | false
  supervisor_protocol_loaded: true | false
  supervisor_console_available: true | false
  broker_required: true | false | conditional
  worktree_required: true | false | conditional
  worker_cohort_required: true | false
  supervisor_worker_gate_status: "passed" | "blocked" | "partial" | "pending"
  allowed_next_actions:
    - plan-only
    - read-only scan
    - initialize broker
    - create worker launch prompts
    - supervisor map
    - wait for worker registration
  blocked_actions:
    - direct solo implementation by Supervisor
    - create worktree without authorization
    - start worker without task assignment
    - commit without confirmation
    - push without confirmation
```

无 `-s` 时，`supervisor_requested=false`、`supervisor_worker_mode=not-required`、`worker_mode_required=false`、`worker_cohort_required=false`、`supervisor_worker_gate_status=not-required`，不得根据任务量或 route 自动强转 Supervisor mode。任务量只影响普通 wizard route、habit mode 和 playdown 执行建议。有 `-s` 时，`supervisor_worker_mode=mandatory`、`solo_execution_allowed=false`、`worker_cohort_required=true`。

## Supervisor Console Panel

When `supervisor_requested=true`, `Task Wizard Output` must also include a visible Supervisor Console Panel:

```yaml
Supervisor Console Panel:
  console_required: true
  console_status: "available" | "broker-missing" | "blocked" | "pending"
  top_like_console_command: ""
  refresh_max_interval_seconds: 10
  finite_demo_command: ""
  map_fallback_command: ""
  command_help: ""
```

The `top` console is read-only. It must refresh no slower than once every 10 seconds; `--interval` values greater than 10 are invalid. Each refresh must include a Worker Progress table with one row per registered independent Codex worker process. The required columns are `PROCESS`, `TASK_PROGRESS`, and `CURRENT_PROGRESS`; if 6 workers are registered, every refresh must show 6 worker progress rows. It also shows task effective status, waves, readiness and next allowed commands in a compact top-like terminal view. If broker state is missing, it must still render `broker_status=missing`; the wizard must not silently omit the control panel.

## V5.8 Browser Surface Removal Boundary

V5.8 removes the former browser UI surface from the Supervisor control plane. The system keeps the single public task entry `$wuyong-task-wizard` and the eight-item task-wizard menu. It is not a Multica clone, not SaaS, not a multi-user hosted platform, not PostgreSQL / Next.js / OAuth, not a real Codex launcher, not PR automation, and not Git automation.

Critical absorption:

- Keep task lifecycle, runtime registry, evidence, validation/report files, daemon-like state shell visibility, ready-task calculation, and manual worker result lifecycle.
- Do not keep browser UI, HTTP service, HTML templates, static scripts, browser launch helpers, browser-facing endpoints, SaaS platform shape, PostgreSQL, OAuth, cloud runtime, multi-user boards, real worker execution, automatic PRs or Git automation.

Allowed inspection surfaces:

- CLI supervisor status / doctor / resume output
- session metadata files
- task DAG and task table in session state
- runtime registry
- worker assignments and prompt files
- result.json summaries
- evidence index
- validation stdout/stderr logs
- final report
- daemon-lite status
- validation result manifest
- session summary and ready-task calculations
- Supervisor Console `top` / `map` / `watch`

Allowed session-local writes:

- start a safe mock dry-run supervisor session through CLI
- start daemon-lite safe mock state shell
- stop daemon-lite by updating `daemon_state.json` to stopped
- validate, stage, ingest, and repair manually supplied worker results through CLI result commands
- rerun existing safe validation commands when explicitly requested by result ingest
- refresh evidence index and final report

The retained manual result path must not start real Codex, automatically run real workers, create worktrees, reset broker, assign reviewers, open a submit-result platform, commit, push, create PRs, delete sessions, edit task graph, or read/write non-Markdown `codex_context` raw content. Sensitive marker handling remains in `supervisor/safety.py`; validate/stage/ingest rejects high-confidence secrets before writing staged results.

## Worker Cohort Status

`Task Wizard Output` 必须同时包含：

```yaml
Worker Cohort Status:
  worker_mode_required: true | false
  worker_mode_reason: "-s supervisor flag" | "--supervisor flag" | "not requested"
  worker_cohort_status: "active" | "manual-launch-required" | "blocked" | "partial" | "not-required"
  worker_floor:
    minimum_workers: 1
    default_independent_worker_target: 3
    safe_dry_run_role_floor: 5
    recommended_workers: "derived from task graph"
    maximum_workers: "task_graph_dependent"
    recommended_reviewers: 1
    recommended_verifiers: 1
  worker_scaling_policy: "start from default target where useful; safe dry-run fixtures cover five roles; add workers only for independent ready tasks"
  worker_exit_policy: "one-shot-exit-after-result"
  broker_status: "initialized" | "missing" | "pending" | "blocked"
  worker_launch_method: "codex-exec-background" | "manual-codex-window" | "bridge-room" | "not-available"
  worker_spawn_status: "active" | "manual-launch-required" | "blocked" | "partial" | "not-required"
  spawned_worker_count:
  registered_worker_count:
  reviewer_count:
  verifier_count:
  worker_runtime_boundary: "independent OS-level Codex process" | "not-required" | "blocked"
  worker_progress_columns:
    - process_no
    - task_progress
    - current_progress
  worker_agent_evidence:
    - agent_no:
      role:
      status:
      assignment:
      pid:
      log_path:
      final_output_path:
      evidence:
  worker_launch_prompts:
    - role:
      command_or_prompt:
  blocked_actions_until_worker_ready:
    - implement code
    - create worktree
    - claim task
    - mark completed
```

Rules:

- 无 `-s`：`worker_mode_required=false`，普通 wizard 流程；不得启用 Supervisor Worker Gate、不得要求 Worker Cohort、不得输出 active Supervisor Console Panel。
- 有 `-s`：`worker_mode_required=true`。
- 有 `-s` 但没有可用 worker：不允许进入实现阶段；输出 worker launch prompts；可以继续 plan-only、read-only scan、authorization draft。
- 有 `-s` 且 worker 可用：必须通过 broker 分配任务，worker 执行，reviewer 审查，Supervisor 收口。
- 有 `-s` 时，runtime `spawn_agent` 子 agent 不能满足 worker 可用条件；只有 independent OS-level Codex process worker 或 bridge / broker 中已注册的独立 Codex 才能让 worker gate 通过。
- Worker 数量由 task graph 决定；default independent worker target is 3，safe dry-run role floor is 5 以覆盖 planning / investigation / implementation / verification / docs-evidence；不得机械要求 6 个或更多 worker processes。任务少于 3 个独立分片时可以少于 3 个 worker，任务更多时按独立 ready tasks 增加。
- Worker 完成 assigned task、提交 result / review result 和 evidence metadata 后必须及时退出或标记 completed，释放资源；Supervisor 根据剩余 task graph 决定是否再启动新 worker。
- Worker Cohort Status 不替代 Habit Mode Status；两者都要输出。
- Worker Cohort Status 不替代 Supervisor Mode Status；两者都要输出。

## Supervisor Worker Gate

如果 `supervisor_requested=true`，进入真实执行前必须通过 Supervisor Worker Gate。

Gate 检查项：

1. Supervisor Mode Status 已输出。
2. Worker Cohort Status 已输出。
3. Task Context Status 已输出。
4. Correction Memory Status 已输出。
5. Habit Mode Status 已输出。
6. Broker Status 已检查。
7. 如果需要 worktree，Authorization Gate 已通过。
8. 如果需要写文件，Policy Decision 已通过。
9. 如果需要执行任务，至少有一个 worker assignment。
10. 如果需要 review，至少有 reviewer assignment 或 reviewer launch prompt。

如果 Gate 未通过：

```yaml
continuation_allowed: false
next_allowed_actions:
  - plan-only
  - read-only scan
  - create worker launch prompts
  - initialize broker
  - register worker manually
  - wait for worker
blocked_actions:
  - direct implementation by Supervisor
  - direct completion claim
  - direct worktree create without authorization
```

## Worker Sub-Agent Acceleration

Worker Codex may spawn or ask for multiple runtime sub-agents inside its assigned task. The worker decides the sub-agent count by task complexity:

- Default worker habit mode is `wuyong-habit-lite`.
- If the assigned task is large, multi-stage, high-risk, or needs broad verification, the worker upgrades to `wuyong-habit-full`.
- `wuyong-habit-lite` starts at least 2 real independent complementary sub-agents.
- `wuyong-habit-full` starts at least 4 real independent agents; workers may scale above 4 when independent ready work and capacity justify it.
- `wuyong-habit-ultra` starts at least 8 real independent agents for explicit ultra / large code-map work.
- The worker may scale sub-agent usage up or down within its assigned task, but must report the final `sub_agent_evidence`.

Worker sub-agents are allowed only when:

- `task_id` is assigned by broker.
- `allowed_paths` / `no_touch_paths` are explicit.
- authorization is satisfied if worktree is used.
- validation commands are known.
- sub-agent outputs are reported back to the worker result.
- raw evidence goes to `ARTIFACT_ROOT`.
- final claim goes through worker result and reviewer gate.

Worker sub-agents may not:

- change task assignment.
- assign other workers.
- bypass Supervisor.
- write outside allowed_paths.
- touch no_touch_paths.
- commit / push / create PR.
- claim global completion.
- alter broker state except through assigned worker result.

Worker result must include:

```json
{
  "task_id": "...",
  "worker_agent_no": "...",
  "sub_agents_used": true,
  "sub_agent_evidence": [
    {
      "role": "...",
      "scope": "...",
      "status": "...",
      "summary": "..."
    }
  ],
  "validation_result": "...",
  "artifacts": [],
  "unverified": []
}
```

## Roles

- User：提出目标、边界和授权。
- Supervisor Codex：当前 task-wizard 会话，负责全局协调和 gate。
- Playdown Supervisor：生成 task graph、waves、gate、recovery。
- Agent Broker：维护 L1 agent / task / review 状态。
- Codex Bridge：L0 message transport，只负责 message transport。
- Worktree Orchestrator：L2 worktree / branch / validation / diff / PR draft。
- Worker Codex：只处理 assigned task。
- Reviewer Codex：只审查 assigned diff / task result。
- Verifier Codex：只验证 acceptance / validation evidence。

## Lifecycle

1. intake
2. plan-only
3. task graph
4. read-only repo scan
5. repo authorization
6. broker init
7. agent registry
8. task assignment
9. worktree binding
10. worker execution
11. reviewer assignment
12. validation
13. verification gate
14. recovery / rerun
15. closeout

## Authorization Boundary

- 缺少 authorization 时，Supervisor 只能 plan / scan / report。
- `read_only_authorized` 只能 scan。
- `write_authorized` 才能 create authorized worktree。
- commit / push / PR creation 始终需要用户明确确认；明确的 commit、push、commit-and-push 或 create PR 指令本身算对应动作确认，不要再要求重复编号确认。范围不清、提交包越界或危险动作仍需补充确认。
- force push 永远禁止。

## Runtime State

Supervisor Codex 必须维护并在关键阶段输出：

- Active Route Skills
- Task Context
- Broker Status
- Supervisor Map
- Worktree Status
- Verification Gate
- Closeout Status

Supervisor Map / Supervisor Console 是 internal support capability。它只读取 broker metadata，或写入安全 supervisor events / supervisor task overlay，不启动真实 Codex、不操控 tmux、不执行 shell、不 commit、不 push、不创建 PR。


Supervisor Console 的 `pause` / `resume` 是 supervisor overlay metadata，不是 worker 终端控制；`mark-blocked` / `mark-unblocked` 是 supervisor metadata，不是代码修改。Supervisor Map 必须同时显示 broker `status`、`supervisor_override` 和 `effective_status`。

`closeout-summary` 是阶段性收口报告，不是任务完成声明。`accepted` 不等于 ready；最终 ready 仍需要 validation、review 和 readiness gate。危险命令必须 blocked，但 broadcast 中的安全文本如 `do not push`、`commit is disabled`、`push is forbidden` 不能按 substring 误判为执行命令。
