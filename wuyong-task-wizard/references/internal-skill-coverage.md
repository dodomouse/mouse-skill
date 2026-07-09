# Internal Skill Coverage

## Public Entry

- wuyong-task-wizard

## Execution Modes

Multi-process bridge / broker / worktree orchestration skills are removed; Supervisor worker cohort routes must report `blocked-control-plane-removed` and ordinary routes stay slice-first.

- wuyong-task-context
- wuyong-context-budgeter
- wuyong-habit
- wuyong-habit-lite
- wuyong-habit-full
- wuyong-habit-ultra
- wuyong-task-playdown

`wuyong-habit` 是 canonical habit execution contract，内部 profile 为 `lite`、`full`、`ultra`。`wuyong-habit-lite`、`wuyong-habit-full` 是内部兼容 modules；根级 `wuyong-habit-ultra` 仍可作为显式兼容入口调用。三者都只作为 compatibility signals，分别强制映射到 canonical `wuyong-habit` profile。显式 `$wuyong-habit-full` 是 strong delegation intent；显式 `$wuyong-habit-ultra` 是 high parallelism planning signal；显式 `$wuyong-workflow-runtime` / workflow / dynamic workflow 是 strong workflow route intent。wizard 必须在 Context Intelligence Preflight 和 Slice Contract 边界后 materialize candidate work units；若 `no_spawn`，必须输出 Delegation Downshift Record。`wuyong-habit-ultra` 只在显式 ultra、超并行 adaptive agents、大型全仓 code-map、接口 / 数据流全局分析，或大型 playdown Worker 当前任务内使用；不新增公开入口、不新增第 7 个菜单。

Habit / workflow execution support 必须维护 Active Agent Pool Record，并在 worker wave、worker close / cleanup、Serial Critical Section entry / exit 和 resume 后重新执行 Agent Pool Continuity Gate。临界区退出后若仍有 `>=2` 个 readonly verifier / auditor units，必须 refill 真实 agent pool 或记录 Downshift Record；不得静默退化为单 agent。role-only checklist、same-session role play、reviewer persona、空 evidence、重复 id 或 partial spawn status 均不能作为真实 agent evidence。

## Standalone Communication Helpers

- wuyong-diagram-designer：通用 Diagram Artifact 内部模块，不是公开入口，不新增菜单项；仅在明确绘图意图下 lazy load。它把自然语言、结构化说明、代码关系、业务流程、状态转换、系统组件或已有图形源文件转换为可编辑 DiagramSpec、确定性 SVG、HTML 和可选 Mermaid/DOT；可与 `wuyong-code-map`、`wuyong-interface-designer`、`wuyong-frontend-business-map` 配合。默认不写文件，保存图形文件必须进入 write contract、Policy Decision 和 Verification Gate。

## Control Plane

P0 control plane skill 是内部控制能力，不是公开入口，不新增主菜单项，并按 route / phase lazy load。

- wuyong-runtime-trace：真实执行阶段记录 tools_used、commands_run、files_read、files_written、agent_evidence、route_skill_evidence、policy_decisions、verification_evidence 和 claim_evidence_map；不记录 raw payload。
- wuyong-policy-enforcer：写文件、删除、shell、git、browser、tmux、knowledge write、context write、task takeover、lease takeover 前输出 Policy Decision。
- wuyong-context-budgeter：resume 默认 minimal bootstrap，输出 resume_load_plan，不加载 raw evidence、全量 task-kb、全部历史 run 或所有 skill 文档。
- wuyong-verification-orchestrator：closeout 前输出 Verification Gate、acceptance_matrix 和 completion_decision；没有 verification gate 不得 claim completed。

P1/P2 control plane skill 只在对应阶段按需启用。

- wuyong-change-impact-reviewer：有 diff 时输出 Change Impact Report 和 rollback plan。
- wuyong-ci-adapter：需要测试、lint、typecheck、build 或 CI 映射时输出 CI Adapter Report。
- wuyong-environment-doctor：CI 或诊断发现环境阻塞时输出 Environment Diagnosis Report。
- wuyong-codereview：对 diff、PR、branch 或提交做资深开发级全局代码审查，先执行可选 Code Map Preflight 和 Knowledge Preflight，再追踪调用链、状态链、数据链、资源链和保护机制；closeout / publish 前可按需运行安全默认的 advisory Codex review helper，finding 必须回到真实代码验证。输出物包括 `codeMapReviewContext`、`code_map_status`、`codeMapQueries`、`codeMapGaps`、`reviewDowngradeRules`、`knowledgeUsageLedger`、`knowledgeContributionProposals`、`inconclusiveItems` 和 `notApplicableItems`。

## Task Intake And Planning

- wuyong-slice-contract
- wuyong-hmex-intake
- wuyong-external-reference-intake
- wuyong-frontend-business-map
- wuyong-code-map
- wuyong-testcase-normalizer
- wuyong-interface-designer
- wuyong-vertical-slice-planner

- wuyong-slice-contract：所有 wizard / playdown 分支进入执行前的内部切片契约能力，生成 primary_goal、primary_output、allowed_reads / allowed_writes / allowed_files、no_touch、max_change_budget、verification_command、done_when、stop_when 和 status；不是公开入口，不新增菜单项。
- wuyong-external-reference-intake：外部文章、PDF、网页、GitHub README、论文、报告或第三方 skill / 工具介绍的 no-vendor intake 能力，输出 Source Card、Claim Map、Adoption Matrix 和 Knowledge / Skill Update Proposal；不是公开入口，不新增菜单项。

## Code Analysis

- wuyong-code-map：分析后端代码、接口 / 数据流、测试覆盖和只做代码地图的统一 code-map 底座；V0.4 可生成项目 `.code-map` 实例协议、授权模型、只读扫描计划和 diff-to-node 候选映射；V0.5 可把 scan-plan JSON 转换为最小 code-map graph / JSONL / SQLite；V0.6 可在授权边界内生成扫描结果、结构候选、structure-result 图谱、图谱审查、新鲜度 / 增量 / diff overlay、静态 explorer/dashboard/guided tour/share pack。它作为 codereview 的可选事实源和影响面输入，不作为公开入口或 finding 判定器；候选和生成节点 / 边默认未验证，真实项目读取或写入必须先有授权。
- wuyong-frontend-business-map：内部前端业务地图模块，分析代码 -> 分析前端代码时作为 `wuyong-code-map` 的前端 adapter；根级 `wuyong-business-map` 需要前端页面/控件业务语义时也可调度它。它生成页面/控件/交互候选、控件业务语义表、手册 / 测试用例映射和点击路径模型，并交由 business-map / code-map 统一 schema、证据和图谱验证规则消费。
- wuyong-interface-designer：分析接口 / 数据流、权限、状态和模块边界 contract。
- wuyong-testcase-normalizer：分析测试覆盖、复现路径、断言和测试用例到前端操作的映射。

## Execution Support

- wuyong-bugfix-discipline
- wuyong-operation-guardrails
- wuyong-diagnose-loop
- wuyong-tdd-slice
- wuyong-optimize-test
- wuyong-chrome-access
- wuyong-runtime-foundation
- wuyong-workflow-runtime
- wuyong-runtime-execution
- wuyong-loop-task
- wuyong-check-version

- 事实类写作：不属于 aiskill execution-support skill；由 task-wizard 识别 `writing.factual` 后 handoff 给外部 `writer-system` / `Factual Writing Engine`，不新增公开菜单项。
- wuyong-chrome-access：foreground ordinary Chrome optional route skill，只在用户显式授权 URL / domain 和前台可见 Chrome 访问时启用；使用当前 Chrome 登录态做只读页面观察、credential redacted metadata、授权下载和 read-only worker request。它不是公开菜单项，不提供 browser control-plane、public HTTP server、Supervisor Web UI 或旧 worker control plane，raw credential export、password read、storage raw export、默认 form-submit 和 destructive action 均阻断。
- wuyong-runtime-foundation：根级共享运行基础设施 skill，提供 runtime core、spawn driver、worktree adapter、agent result cache 和 runner primitives；由 wizard / habit / playdown / workflow / code-map 按需消费，不新增公开菜单项，不恢复旧 Supervisor / broker / bridge / worktree scheduler。spawn driver 只能把 materialized work units 转成真实 host delegation request；host 不支持时返回 `host_capability_required`，不能把 checklist 记为 agent evidence。
- wuyong-workflow-runtime：根级动态工作流编排 facade，用于当前 active slice 内的 Workflow Runtime Contract、work units、ultra habit wave、adversarial verifier wave、auditor wave、synthesis 和 verification gate；它消费 wuyong-runtime-foundation，不再拥有底层 runner；它是 direct advanced / optional route skill，不新增公开菜单项。显式 `$wuyong-workflow-runtime` 是 strong workflow route intent；如果没有真实 delegation，workflow route packet 必须写明 `host_capability_required` / policy / conflict / boundary reason，不能 silent no_spawn。Verifier / Auditor Wave 必须是 readonly work units，并在临界区后按 continuity gate refill 或 downshift。
- wuyong-runtime-execution：根级 Runtime Execution Skill Layer，只通过 workflow-runtime after_decompose hook 或 `task_type == execution` optional route 使用；它接收已物化 `work_unit`，调用 `aiskill.runtime_bridge.execute(work_unit)` 真实执行 process / command / API / workflow / observation adapter，采集 `backend_state`、`frontend_state`、`electron_state`、`logs`、`api_response`、`process_state` 和 artifact evidence。它不规划、不调度、不新增菜单、不替代 workflow-runtime / wizard / habit / loop；没有 state_change、observation、artifact evidence 和独立 Verification Gate 时不得 claim done。
- wuyong-optimize-test：根级 Test Co-change Gate，可显式调用，也可由 wizard 在 bugfix、small-task、formal vertical-slice / test-complement 和 publish gate 中按需挂载；它创建或复用当前 `IMPLEMENTATION_ROOT` 的 `test/`，维护 `test/test-manifest.json`，把行为代码改动映射到测试、验证证据或 `waived_by_user`，不新增菜单项。
- wuyong-loop-task：根级显式 Loop Task facade，只在用户明确调用 `$wuyong-loop-task` / “使用 wuyong-loop-task” / “把这个任务设计成 loop task” 时，把长期工程任务整理成 discovery / handoff / verification / persistence / scheduling contract、state seed、maker/checker verification 和 workflow-runtime handoff；不作为公开菜单项，不自动后台，不执行 runner，不创建 worktree，不恢复 Supervisor / broker / bridge。
- wuyong-check-version：根级外置 skill / 能力包版本检查入口，只在用户明确要求检查 `superpowers`、`cli-anything`、`ralph-codex` 或类似第三方 skill 上游更新时使用；它只读取本机安装路径和公开上游 Git metadata，输出 `update_available` / `up_to_date` / `not_installed` / `upstream_unreachable` 等状态和升级建议，不自动执行升级命令，不 vendor 第三方源码。

## Evidence And Knowledge

- wuyong-correction-memory
- wuyong-evidence-guardian
- wuyong-knowledge-router
- wuyong-knowledge-distiller
- wuyong-business-map
- wuyong-closeout-sync

- wuyong-business-map：根级业务地图 / 业务知识图谱 skill，用于 source registry、claim-source 映射、ontology、知识图谱、验证缺口、外部对象公开资料边界、证据转译和文档生成治理；默认允许联网检索公开资料，但必须记录 source registry 和 claim-source 映射；不新增 task-wizard 菜单项，默认 proposal-first，写入目标知识库必须有授权和 Policy Decision。

## Correction Memory

- wuyong-correction-memory：内部 preflight recall、live correction capture、Avoidance Checklist、duplicate / recurrence 处理和 closeout promotion proposal。

## Task Context

- wuyong-task-context：内部全局任务编号、task-record / run-record / resume-card、task-kb、lease、resume protocol 和 closeout footer 能力；不新增公开入口；resume 时与 wuyong-context-budgeter 配合输出 roots、effective_config 和 resume_load_plan。

## Removed Legacy Control Plane

旧 Codex Bridge、Agent Broker、Supervisor Worker Cohort、Supervisor Console、Broker Status、Supervisor Map、tmux worker pool、OS worker control plane 和 `codex-exec-background` 均为已移除控制面，不属于当前 executable route。任何 `-s` / `--supervisor` 或历史 bridge / broker 请求只能返回 `blocked-control-plane-removed`，不得启动、登记、附着或伪造旧 worker cohort。

当前版本只允许在 active slice 内通过 `wuyong-runtime-foundation.spawn-driver` 或 host-mediated workflow 把 materialized work units 转成真实 host subagent delegation。真实 agent evidence 必须有 `runtime_agent_id` 或 `spawn_call_id`；旧 Supervisor / broker / bridge 术语不得作为当前执行证据。

## Worktree Orchestrator


## Parallel Agent Worktree Route

V8.0 superseded note: 当前 active runtime design 使用 `wuyong-runtime-foundation` 的 spawn driver、worktree adapter、agent result cache 和 runner primitives。旧 parallel-agent-worktree route 只能作为历史/兼容说明，不得恢复 broker / bridge / worktree scheduler、tmux worker pool 或 OS worker control plane。

- `large-playdown.parallel-agent-worktree` 只能解释为历史名称 / compatibility label，不是公开菜单项，也不是可恢复的 Supervisor route。
- 当前等价执行必须走 active slice、Slice Contract、Agent Pool Continuity Gate、Active Agent Pool Record、Serial Critical Section Record、Downshift Record 和 Verification Gate。
- worker runtime boundary 只能由 host 支持的真实 subagent delegation 证明；缺少 host capability 时输出 `host_capability_required`，不得用旧 PID/log path/console 字段冒充。
- 缺少 authorization 时，route status 必须是 blocked / needs_user_decision；只能 plan / scan / report。
- `dry_run_only` 只能 synthetic dry-run；`read_only_authorized` 只能 scan；`write_authorized` 加 ready report 才能进入 authorized path。
- commit / push / PR 创建仍需用户明确授权；明确的 commit、push、commit-and-push 或 create PR 指令本身算对应动作授权，不要再要求重复编号确认，route 本身不得自动执行。

## Audit

- wuyong-skill-auditor
- scripts/audit_skill_cluster.py
- scripts/run_all_checks.py

## Healthcheck

- `healthcheck.quick`
- `healthcheck.current-install`
- `healthcheck.full`
- `healthcheck.full-install`
- `wuyong-skill-auditor` is `conditional-pending` until audit / checks actually run.
- `scripts/*` commands are command evidence, not skills.
- Healthcheck Result Matrix records selected_healthcheck_mode, target_platform, commands_planned, commands_run, structured_result, CODEX_HOME, repo_branch, git_status_short, registry_skill_count, installed_skill_count, install_drift, failed_checks, blocked_checks, partial_or_unverified_items and final_healthcheck_decision.

## Rule

All non-legacy internal skills should appear with full canonical names in either routing-matrix.md, SKILL.md, prompt-packs/task-wizard.md, or this coverage file.
Execution mode skills must also appear in `references/routing-matrix.md` branch rows or this coverage file: new tasks start with canonical `wuyong-habit` + `profile=lite`, confirmed multi-stage / large execution upgrades to `profile=full`, and explicit ultra / very large code-map execution may upgrade only the current active slice to `profile=ultra`.
The six public wizard routes must expose compact route-skill status in `Active Route Skills` during execution without turning optional skills into a long required chain. After closeout, same-dialogue continuation must revalidate active route skill evidence before continuing. Task number resume must reload `wuyong-task-context`, `wuyong-context-budgeter`, Correction Memory Status, Context Budget Status, and Active Route Skills before execution.

## Agent-Friendly Project Starter

Agent-friendly scaffold 是 `wuyong-task-wizard` 的 explicit optional gate，不是默认主菜单项，也不是新的公开 skill 入口。

Internal route:

- `new-project.agent-friendly-plan`
- `new-project.agent-friendly-scaffold`

Plan route uses `wuyong-task-context`, `wuyong-context-budgeter`, `wuyong-habit`, `wuyong-correction-memory`, `wuyong-hmex-intake`, `wuyong-interface-designer`, `wuyong-vertical-slice-planner`, `wuyong-evidence-guardian` and `wuyong-closeout-sync`.

Scaffold route additionally requires `wuyong-operation-guardrails` and `wuyong-policy-enforcer` before any file write. It uses `scripts/scaffold_agent_friendly_project.py` and `templates/agent-friendly-project/` after the user confirms target directory, write authorization, file list, allowed_paths, no_touch_paths and validation commands.

Scaffold defaults:

- no overwrite
- no git init
- no commit
- no push
- no PR creation
- raw evidence does not enter Markdown context

## Publish Push Route

Publish / commit / push / PR 是 `wuyong-task-wizard` 的 explicit optional gate，不是默认主菜单项，也不是新的公开 skill 入口。

Internal route:

- `publish.package-push`

Route uses `wuyong-task-context`, `wuyong-context-budgeter`, `wuyong-habit`, `wuyong-correction-memory`, `wuyong-policy-enforcer`, `wuyong-verification-orchestrator`, `wuyong-change-impact-reviewer`, `wuyong-closeout-sync`, `wuyong-evidence-guardian` and `wuyong-knowledge-router`.

Publish defaults:

- commit and normal push require explicit lifecycle request and gate confirmation
- push requires separate confirmation
- force push is prohibited
- current project code changes are in scope after verification
- repo-local authorized CONTEXT_ROOT / KNOWLEDGE_ROOT proposal or knowledge files may be included
- global KNOWLEDGE_ROOT outside the current repo requires explicit repo / branch / allowed_paths confirmation
- raw ARTIFACT_ROOT evidence, logs, traces, screenshots, videos, binary artifacts and secrets are excluded
