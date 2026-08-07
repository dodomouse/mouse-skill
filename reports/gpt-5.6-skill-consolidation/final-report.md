# GPT-5.6 Skill Consolidation Final Report

> 本报告中的 `SELF` 表示“包含本报告的最终提交”。提交 SHA、`origin/main == HEAD`
> 和最终 `git status --short` 只能在提交与 push 后确定；以下字段明确保留为 post-commit
> 检查，不预测尚未发生的 Git 结果。

```yaml
starting_commit: f20f6a10fc7b482d4b2b6483773b354ce33b6227
ending_commit: SELF
ending_commit_verification: git rev-parse HEAD
branch: main
working_tree_status: SELF post-commit clean check recorded in final handoff
public_skills_before: 8
public_skills_after: 5
internal_modules_before: 30
internal_modules_after: 8
component_audit_count: 78
component_decision_counts: {delete: 24, merge: 27, retain: 18, retain_as_script_only: 9}
deleted_components:
  - wuyong-habit-ultra
  - wuyong-task-wizard/supervisor
  - wuyong-habit
  - wuyong-habit-full
  - wuyong-habit-lite
  - wuyong-hmex-intake
  - wuyong-interface-designer
  - wuyong-testcase-normalizer
  - wuyong-vertical-slice-planner
  - wuyong-environment-doctor
  - prompt-packs
  - profiles
  - scripts/migrations/20260429-bootstrap-wuyong-habit-modes.py
  - scripts/migrations/20260429-patch-wuyong-habit-agent-counts.py
  - someprompt/disabletui.md
  - scripts/habit_closeout_contract.py
  - scripts/habit_full_load_gate.py
  - scripts/habit_runtime_registry.py
  - scripts/render_prompt_pack.py
  - scripts/sync_codex_prompts.py
  - scripts/token_savings_closeout_gate.py
  - scripts/validate_profile.py
  - scripts/wizard_task_queue.py
  - scripts/wuyong_task_wizard.py
deleted_supporting_files:
  - docs/slash-commands/
  - test/autonomous_runner_fixture.py
  - test/test_autonomous_dispatcher.py
  - templates/agent-friendly-project
  - scripts/run_agent_friendly_project_starter_selftest.py
  - scripts/run_delegation_retirement_contract_selftest.py
  - scripts/run_session_summary_selftest.py
  - scripts/run_task_context_unique_id_selftest.py
  - scripts/run_task_wizard_delegation_continuity_selftest.py
  - scripts/run_wizard_delegation_decision_selftest.py
  - scripts/run_communication_artifact_gate_selftest.py
  - scripts/run_context_intelligence_e2e_selftest.py
  - scripts/run_context_intelligence_rehearsal_selftest.py
  - scripts/run_shared_memory_selftest.py
  - scripts/run_session_renewal_launcher_request_selftest.py
  - scripts/run_task_context_session_renewal_selftest.py
  - scripts/run_habit_closeout_contract_selftest.py
  - scripts/run_habit_agent_cleanup_gate_selftest.py
  - scripts/run_habit_adaptive_concurrency_selftest.py
  - scripts/run_habit_adaptive_conflict_selftest.py
  - scripts/run_habit_adaptive_scaling_selftest.py
  - scripts/run_habit_full_hard_gate_doc_selftest.py
  - scripts/run_habit_gate_selftest.py
  - scripts/run_habit_runtime_contract_selftest.py
  - scripts/run_habit_agent_pool_continuity_selftest.py
  - scripts/run_habit_subagent_reattach_gate_selftest.py
  - scripts/run_prompt_pack_selftest.py
  - scripts/run_profile_selftest.py
  - scripts/run_sync_codex_prompts_selftest.py
  - scripts/run_token_savings_closeout_gate_selftest.py
  - scripts/run_wizard_task_queue_selftest.py
  - wuyong-task-wizard/scripts/wizard_task_queue.py
  - templates/shared-memory/
deleted_projection_files:
  - scripts/migrations/README.md
  - wuyong-task-wizard/internal-modules/module-versions.md
merged_components:
  - wuyong-loop-task -> wuyong-workflow-runtime
  - wuyong-workflow-runtime/scripts/autonomous_dispatcher.py -> wuyong-workflow-runtime
  - wuyong-skill-auditor -> wuyong-skill-maintenance
  - wuyong-ci-adapter -> wuyong-verification-gate
  - wuyong-codereview deterministic diff/scope/provenance -> wuyong-verification-gate; unsafe Codex/GitHub launcher retired; reviewer execution remains a host-supplied boundary
  - wuyong-operation-guardrails -> wuyong-policy-enforcer
  - wuyong-task-playdown -> wuyong-workflow-runtime
  - wuyong-slice-contract -> wuyong-workflow-runtime
  - wuyong-context-budgeter -> wuyong-task-context
  - wuyong-correction-memory -> wuyong-artifact-provenance
  - wuyong-evidence-guardian -> wuyong-artifact-provenance
  - wuyong-runtime-trace -> wuyong-artifact-provenance
  - wuyong-closeout-sync -> wuyong-artifact-provenance
  - wuyong-knowledge-router -> wuyong-artifact-provenance
  - wuyong-knowledge-distiller -> wuyong-artifact-provenance
  - wuyong-external-reference-intake -> wuyong-business-map
  - wuyong-frontend-business-map -> wuyong-code-map + wuyong-business-map
  - evidence manifest, trace and claim-evidence schemas -> wuyong-artifact-provenance
  - frontend map schemas and fixtures -> wuyong-code-map + wuyong-business-map
  - scripts/command_guard_engine.py -> wuyong-policy-enforcer
  - scripts/communication_artifact_gate.py -> wuyong-artifact-provenance
  - scripts/context_intelligence_runtime.py -> wuyong-task-context + wuyong-artifact-provenance
  - wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py -> wuyong-task-context + wuyong-artifact-provenance; legacy HOT/WARM/COLD pool retired
  - scripts/habit_concurrency.py -> wuyong-task-wizard + wuyong-workflow-runtime
  - scripts/habit_gate.py -> wuyong-workflow-runtime + wuyong-verification-gate
  - scripts/habit_subagent_reattach_gate.py -> wuyong-workflow-runtime + wuyong-task-context
  - scripts/session_renewal_gate.py -> wuyong-task-context + decision-gate
retained_as_script_only_components:
  - scripts/habit_agent_cleanup_gate.py -> four-value persisted cleanup-status vocabulary required by the no-touch CodexMgr validator; no evaluator, CLI, route or Skill
  - wuyong-check-version -> wuyong-skill-maintenance
  - wuyong-runtime-foundation -> internal-runtime/foundation
  - wuyong-runtime-execution -> internal-runtime/execution-adapter
  - registry and capability consistency tooling -> scripts/wuyong_skill_versions.py + scripts/validate_skill_capabilities.py + Registry builders
  - internal-runtime/execution-adapter -> wuyong-task-wizard/internal-runtime/execution-adapter
  - internal-runtime/foundation -> wuyong-task-wizard/internal-runtime/foundation
  - internal-runtime/test-evidence -> wuyong-task-wizard/internal-runtime/test-evidence
  - internal-runtime/verification -> wuyong-task-wizard/internal-runtime/verification
retained_components:
  - wuyong-task-wizard -> wuyong-task-wizard
  - wuyong-task-resume -> wuyong-task-resume
  - wuyong-code-map -> wuyong-code-map
  - wuyong-business-map -> wuyong-business-map
  - wuyong-workflow-runtime -> wuyong-workflow-runtime
  - wuyong-chrome-access -> wuyong-chrome-access
  - wuyong-diagram-designer -> wuyong-diagram-designer
  - wuyong-policy-enforcer -> wuyong-policy-enforcer
  - wuyong-task-context -> wuyong-task-context
  - wuyong-task-init -> wuyong-task-init
  - scope-lock -> internal-runtime/scope-lock
  - verification-gate runtime -> wuyong-verification-gate
  - decision-gate -> internal-runtime/decision-gate
  - Task Context secure snapshot schema and platform adapters -> wuyong-task-context
  - evidence and knowledge proposal templates -> templates + wuyong-artifact-provenance
  - wuyong-artifact-provenance -> wuyong-artifact-provenance
  - wuyong-skill-maintenance -> wuyong-skill-maintenance
  - wuyong-verification-gate -> wuyong-verification-gate
retained_target_capabilities:
  - public: wuyong-task-wizard, wuyong-task-resume, wuyong-code-map, wuyong-business-map, wuyong-workflow-runtime
  - registered internal: wuyong-chrome-access, wuyong-diagram-designer, wuyong-policy-enforcer, wuyong-verification-gate, wuyong-task-context, wuyong-task-init, wuyong-artifact-provenance, wuyong-skill-maintenance
  - unregistered runtime: scope-lock, decision-gate, foundation, execution-adapter, test-evidence, verification
  - script/schema only: deterministic version comparison, registry/capability consistency tooling, secure snapshot platform adapters, evidence/knowledge proposal schemas, and the no-touch CodexMgr four-value cleanup-status vocabulary
deterministic_capabilities_preserved:
  - real Git diff Scope Lock, Dirty Patch, expected paths/roots, no_touch, rename/ignored-file and Changed File/Acceptance checks
  - bounded exact-target late Scope authorization plus unchanged full-repository final audit
  - Policy Enforcer 0.11 with allow|block|needs_user_decision, wrapper/.exe/BusyBox destructive classification, untrusted serialized requests and exact target/scope-bound host-only AuthorizationContext
  - native command discovery, exit/output/oracle/mapping verification, context-bound single-use Host route admission, one canonical 13-class independent-review policy and fixed-diff fresh-minimal review provenance validation; external reviewer execution is host-supplied
  - CAS snapshot binding, bounded recovery, failure fingerprint, path conflict and unknown-outcome reconciliation
  - canonical `.update.lock` with descriptor/path identity hardening and bounded timeout; descriptor-bound result intake and terminal-safe assignment/result transitions
  - anchored artifact identity/integrity, manifest/claim/source digest closure, real-byte secret scan and restricted fail-closed
  - reproducible Code/Business maps, diagram renderer/validator/patcher and deterministic version comparison
  - Chrome host adapter, safe execution adapter and registry/capability generators
security_capabilities_preserved:
  - Scope Lock remains independent and fail closed
  - force push and PR creation remain permanently blocked
  - serialized request fields cannot self-authorize commit, push, publish or branch operations; trusted host decisions bind an instruction SHA-256
  - destructive shell authorization binds exact command/request/Host targets to Host scopes and never marks an authorized destructive command safe
  - unauthorized commit/push/publish, repository-external write, production mutation, irreversible migration, credential and external-cost boundaries
  - symlink/reparse rejection, secure control-file reads, output redaction and browser session/domain boundaries
  - Workflow contract/work-unit paths reject absolute, UNC, drive, URI, backslash, NUL and traversal input; lock acquisition and result intake fail closed
  - high-risk review remains inconclusive unless a registered in-process HostReviewVerifier validates a non-serialized host receipt and binds distinct reviewer/implementer identities, fresh-minimal context, Git/task diff, Scope session and reviewer-owned evidence; a registered host-supplied verifier authenticates the receipt, while the repository validates registry/binding/context and does not launch the reviewer
  - every completion PASS consumes a process-local opaque Host route-admission capability bound to route projection, repository, task, Scope session and full Verification contract digest; mismatch and replay consume the nonce and fail closed
persistence_capabilities_preserved:
  - project-local canonical workflow state and current snapshot
  - revision/full-digest CAS, lease/concurrency protection and atomic replace
  - cross-version-compatible `workflow-state.json.update.lock`, bounded lock recovery and non-reopenable terminal work-unit state
  - POSIX anchored descriptors and Windows verified-parent handle storage
  - resume validation, snapshot/state binding, evidence ledger, artifact links and fail-closed persistence
legacy_alias_behavior:
  canonical_map_shape: object keyed by alias name
  canonical_load_components: empty array on every alias
  activation_projection:
    legacy_aliases: ordered array of matched alias names
    requested_modifiers: deduplicated array derived from scalar route_modifier entries
    normalization_records: array whose legacy records carry loaded_components=[]
  guarantees: centralized-normalization-only; no-retired-skill-load; no-artifact; no-confirmation
wizard_line_count_before: 300
wizard_line_count_after: 127
ordinary_task_load_path_before: Wizard + six Registry-loaded ordinary-route modules
ordinary_task_load_path_after: Wizard only; Scope Lock and required Verification are deterministic calls, not routed modules
tests_run: "protected quick=69; consolidation traceability=12; final protected full-install=105 top-level checks"
tests_passed: "protected quick=68; consolidation traceability=12; final protected full-install=104"
tests_failed: "protected quick=0; consolidation traceability=0; final protected full-install=0"
tests_skipped: "protected quick=1 (path-boundary platform skip); final protected full-install=1 (path-boundary-selftest platform skip)"
final_protected_full_install:
  command: py -3 scripts/run_all_checks_protected.py --mode full-install --format json --summary-only --progress never
  exit_code: 0
  status: PASS
  elapsed_seconds: 1166.166
  check_count: 105
  summary: {passed: 104, skipped: 1, failed: 0, partial: 0, blocked: 0, timeout: 0, unverified: 0}
  failed_checks: []
  skipped_checks: [path-boundary-selftest]
  count_semantics: top-level checks only; nested platform skips are reported by their owning suites and are not double-counted
first_protected_full:
  total: 110
  passed: 104
  failed: 5
  skipped: 1
  status: fail_then_fixed
  failures:
    - session-summary-selftest: loaded deleted supervisor/session_summary.py
    - task-context-unique-id-selftest: called deleted allocate_task_no and contradicted the zero-task-id Direct Execution contract
    - codexmgr-delegation-contract-selftest: read deleted command_guard_engine.py and habit_runtime_registry.py
    - delegation-retirement-contract-selftest: required four retired Habit/delegation scripts to exist
    - agent-friendly-project-starter-selftest: read deleted prompt-packs/agent-friendly-project.md
  resolution: stale runners and wiring were deleted, retained behavior moved to canonical runtime tests, and negative residual guards now reject restoration; none was a regression in a retained deterministic capability
known_existing_failures:
  phase_1_historical_findings:
    - finding: task-init Windows symlink privilege WinError 1314 (35/37 at baseline)
      current_status: resolved
      resolution: unavailable Windows symlink privilege is now an explicit platform SKIP rather than a false FAIL, while non-privileged path-boundary checks still run
    - finding: wizard-runtime-persistence used a POSIX-only secure control-file reader
      current_status: resolved
      resolution: current Task Context and Resume use the Windows verified-parent, reparse-safe, named-mutex and handle-based storage path as well as POSIX anchored storage
    - finding: decision-gate stale-lock probe timed out
      current_status: resolved
      resolution: canonical Decision Gate stale-lock recovery and timeout regression now passes
new_failures: "protected quick=0; final protected full-install=0"
residual_risks:
  - the final protected full-install is PASS at 104 PASS / 1 platform SKIP / 0 FAIL across 105 top-level checks; the SKIP is not counted as PASS
  - 317 task-start ignored `.pyc` current states were explicitly accepted by the user and remain `waived_by_user`; this does not prove their prior contents were preserved and is not Verification PASS
  - the intermediate broad root unittest run completed 8,254 tests with 1 FAIL, 1 ERROR and 71 SKIP; both non-pass outcomes were nested Windows SafeNet timeout surfaces (`verification-gate-selftest` at 300s and the check-version child at 180s, while that child later passed in 223.58s). The final official protected runner completed without failure under its unchanged 600s per-check containment
  - external-projects registry and upstream audit files are no_touch historical projections; retired names there are not installation, routing, Registry, capability or runtime facts
  - output/ and upstream-audits/ are explicitly no_touch in the current external Scope session; output/Wuyong_Loop_Task_Skill_Implementation_Report.md plus upstream-audits/loop-engineering-v260615/{source-card.md,claim-map.md,adoption-matrix.md form an isolated superseded documentation island that still recommends the retired loop facade, but no README, Registry, installer, capability, version source, loader or current docs projection links to them, so they were preserved as a documented no_touch residual rather than rewritten
  - the no-touch CodexMgr tree still contains complete Habit-named UI, API and database implementation/schema/state surfaces; this consolidation does not claim repository-wide zero Habit residual
  - host-only AuthorizationContext blocks serialized requests from self-authorizing, but trusted host-process injection remains the trust anchor; cryptographic host/user-intent attestation is not implemented by this repository
  - Host route admission is process-local authority, not cryptographic external attestation; arbitrary code already inside the trusted Host process remains inside that trust boundary
  - Workflow runtime_agent_id and spawn_call_id are caller-provided identity references; Runtime validates structure, immutability and result binding but does not authenticate caller provenance or treat either field as Host attestation
  - shell syntax checks unavailable on this Windows host remain explicit WARN/SKIP, never PASS
  - production ships no default HostReviewVerifier; the legacy Codex/GitHub launcher was intentionally retired because it lacked timeout, containment, redaction, bounded Artifact capture and unknown-outcome handling. External reviewer execution must be supplied by the trusted Host; this repository preserves the fail-closed verifier-registry/binding/context validation contract, not an executable review adapter
  - the Wizard public source hash does not cover internal-module content; new deterministic validation binds internal Registry paths/lists/commands, but per-module content hashes are not published
  - a subagent accidentally created local branch `8` by misusing a read-only branch-inspection command; it was deleted immediately, and final Git verification confirms current branch `main` with no `refs/heads/8`. This incident did not authorize branch creation.
commit: SELF
push_status: SELF origin/main == HEAD check recorded in final handoff
```

## 删除与合并结论

`wuyong-habit-*`、HMEX、Interface Designer、Testcase Normalizer、Vertical Slice
Planner、Environment Doctor、prompt packs、profiles、Supervisor 与普通 review/plan/
summary 方法论由 `GPT-5.6 Sol+` 原生完成，不再作为 Skill 或 Module 加载。两个可重建旧
Habit 架构的 one-shot migration 脚本和无生成器的重复 module version 投影也已删除。No-touch
CodexMgr 已证明消费的 cleanup status 常量只保留四值 vocabulary；Habit evaluator、CLI、route 与 Skill 仍删除。旧
`wuyong-loop-task` 只归一化为 Workflow Runtime 的 bounded-recovery modifier；公开
Check Version 的确定性版本比较迁入 Skill Maintenance。
孤立的 `docs/slash-commands/{README,pickup,handoff,closeout-review,skill-audit}.md`、外部 prompt
同步器及其 self-test 同步删除；它们分别复制 Resume/Task Context、Verification 与 Skill
Maintenance，并且没有剩余安装或 Registry consumer。

Policy/Guardrails、CI/Review/Verification、Evidence/Trace/Closeout/Knowledge、Context
Budget/Task Context、External Intake/Business Map、Frontend Source/Business Map 分别合并到
单一 canonical 能力。Workflow 内无生产调用方的 `autonomous_dispatcher.py` 第二 CLI 也已合并
回 `workflow_orchestrator.py + autonomous_loop.py`；旧 dispatcher test/fixture 删除前完成确定性
断言迁移，不保留 slice-contract/receipt 第二生命周期。旧 Task Context shared-memory helper、
HOT/WARM/COLD templates、专用 runner 与聚合接线也已退役；canonical snapshot/resume links 仍归
Task Context，manifest/claim/source integrity 仍归 Artifact Provenance，不建立第二套 context index。
完整逐组件事实、引用、测试、安装影响和决策见
`component-audit.json`（78 个组件）。`deleted_components`、`merged_components`、
`retained_components`、`retained_as_script_only_components` 与这 78 项审计使用相同组件级粒度；
`retained_target_capabilities` 是重构后目标拓扑的库存投影，不是额外 decision 清单。审计逐项覆盖
17 个根级 `scripts/*.py` 组件记录，其中 9 项判定为 `delete`、7 项判定为 `merge`、1 项判定为
`retain_as_script_only`，实际物理移除 16 个；两个 migration 组件、嵌套 Workflow dispatcher facade
和嵌套 legacy Task Context shared-memory helper 另有独立审计记录。被删 source mirror、专用 self-test
runner、fixture、scaffold、重复 wrapper 和投影不额外增加组件数，而是在
`deleted_supporting_files` 与 `deleted_projection_files` 中单列物理路径。

## 保留能力及原因

模型即使能理解这些工作，也不能仅靠提示词保证以下事实，因此继续保留确定性实现：真实
Git diff Scope Lock、Dirty Patch 与 `no_touch`；高风险 Policy Decision；真实命令、oracle、
Acceptance/Changed File 映射、所有 PASS 必需的一次性 Host route admission，以及由单一 13 类
policy 触发并经 Host registry fail-closed 绑定的
独立高风险 review policy/receipt validation（实际 reviewer 由可信宿主提供）；CAS secure snapshot、lease、resume、
bounded recovery、failure fingerprint、path conflict 与 unknown-outcome reconciliation；
Artifact manifest/provenance/redaction；Code/Business Map schema 与 validator；Chrome adapter；
diagram renderer/validator/patcher；确定性版本比较。

## 普通任务成本

普通 Direct Execution 只读取 Wizard 入口：不加载 route Module、Task Context、Workflow、
Habit、Correction Memory 或 Knowledge Module，不创建 task id、`codex_context`、
`codex_artifact` 或完整计划。写任务仍调用独立 Scope Lock，完成权仍属于 Verification Gate；
这两项不是默认上下文方法论层。

同一约 1,400 个 Dirty Paths 的 active Session 单样本中，late authorization 的 clean target 从
`>120s` timeout 降到 `0.677s`（2 次 instrumented `_run_git` + 1 次 case probe），dirty target
为 `1.021s`（3+1）；clean 改善下界 `>177.25x`。该 Windows 单样本不是 SLA，也不属于起始
commit delta；final Scope audit 仍全仓复算，未用安全性换取速度。

## 最终回答

1. 删除的是模型原生分析、计划、普通拆分、接口设计、测试整理、环境诊断、普通 review、
   并发选择、总结和知识分类方法论。
2. 保留的是确定性、安全、持久化、宿主适配、外部访问、schema/renderer/validator 和用户专属
   规则。
3. 普通任务只加载 Wizard；Scope/Verification 按写入与验收需要执行，不进入 Managed Runtime。
4. 不存在 active 重复控制层。Scope Lock 独立；Policy、Verification、Artifact Provenance、
   Task Context 与 Workflow 各只有一个 canonical owner；bounded recovery 只有
   `autonomous_loop.py` 状态机，orchestrator 只做状态绑定、CAS 与 evidence reconciliation。
5. 当前实现、Registry、capability、schema、安装投影、测试和 active 文档已对齐；Windows
   secure snapshot 已按真实实现声明并验证。`external-projects/` 的退役名称属于明确 no_touch
   的历史上游审计投影，不参与当前安装或路由，不构成 active 实现/文档漂移。
6. 成本降低不是目录数字替换：discoverable Skill `8 -> 5`（-37.5%）、registered Module
   `30 -> 8`（-73.33%）、Skill Markdown `1131 -> 619` 行（-45.27%）、registered reference
   `180 -> 78` 个且 `9050 -> 3247` 行（-56.67% / -64.12%）、普通启动文件 `7 -> 1`
   （-85.71%）、普通 route Module `6 -> 0`（-100%）。保留的 205 个确定性脚本承载安全、
   持久化、验证、地图和宿主适配，而普通任务不再加载这些 Managed Runtime 方法层。

## 验证与剩余风险

Phase 1 的 live worktree quick 输出记录为 75 checks：70 PASS、3 FAIL、2 SKIP。三项 FAIL
分别是 Task Init 的 Windows symlink privilege `WinError 1314`（当时 35/37）、Wizard Runtime
Persistence 的 POSIX-only control-file reader、Decision Gate stale-lock timeout；两项 SKIP 是
平台 symlink 能力限制。这是当时实跑记录，不是回溯推断。重构中前述实现缺口已修复；仍无法
在当前平台执行的专项只保留为合法 SKIP。

已完成的定向验证包括：Task Context 71 项（63 PASS、0 FAIL、8 项 POSIX-only SKIP；匹配绑定的
历史 route id 仍可保存与恢复，不匹配 route 继续 fail closed）、Workflow orchestrator security/kernel 15/15（Windows 实跑；POSIX-only owner/mode 分支未在本机执行）、Workflow Runtime 7 个
canonical suites、canonical bounded loop 46 cases（Windows 上 45 PASS、0 FAIL、1 个 POSIX-only
relative-executable/path-hash SKIP；Windows relative executable/hash case PASS）、
Host runner argv/deadline/evidence/result-binding/fixed-System32-taskkill 4/4、capability 41/41、consolidation 12/12、Artifact Provenance 19/19、Code Map 8 个 executable
checks、Business Map 6 个 platform-wrapper commands 加 1 个 function-contract check（consolidated
intake 30/30 internal checks）、Policy 207/207、Verification Gate（12 个 task-scope-review fixtures、
2 个 Code Map context cases、11 个 serialized provenance cases、13 个 Host-boundary review-bundle
cases、12 个 canonical runtime contract/route/Review cases（1 个 Host-route + independent-Review 正向集成、6 个 full-contract route-binding tamper rejection、5 个 invalid-contract fail-closed rejection）、1 个 Windows symlink 合法 SKIP）、13 类
Review route、Diagram validator/renderer/patcher、Skill
Maintenance、pressure、docs list、version、Registry/capability consistency，以及 legacy alias
canonical object map 到运行时数组投影（`legacy_aliases`、`requested_modifiers`、
`normalization_records`）和零组件加载语义。Check Version behavior wrapper 在 360 秒 outer
containment 内定向 PASS；测试内部 Git/进程 timeout、关系判定与 oracle 未放宽。最终 protected quick
为 69 checks（68 PASS、0 FAIL、1 合法平台 SKIP）；最终 protected full-install 为 105 个顶层检查
（104 PASS、0 FAIL、1 个 `path-boundary-selftest` 平台 SKIP），且无 partial、blocked、timeout 或 unverified。

No-touch CodexMgr 消费者的五项定向兼容回归均已实跑 PASS：
`py -3 scripts/run_codexmgr_schema_selftest.py`（1.170s）、
`py -3 scripts/run_codexmgr_web_localonly_selftest.py`（1.015s）、
`py -3 scripts/run_codexmgr_control_command_selftest.py`（5.192s）、
`py -3 scripts/run_codexmgr_api_test_helpers_selftest.py`（0.732s）和
`py -3 scripts/run_codexmgr_api_security_selftest.py`（1.444s）。这组证据验证保留的最小
cleanup-status vocabulary 没有破坏真实消费者，但不替代最终 protected aggregate。

中间广域命令 `py -3 -m unittest discover -s test -p 'test_*.py'` 实跑 1,297.154s，共运行
8,254 项，其中 1 FAIL、1 ERROR、71 SKIP（其余 8,181 项成功）。ERROR 是
`test_behavior_suites.RepositoryBehaviorSuites.test_check_version_skill_selftest` 的 180s child
timeout；同一 child 在嵌套 quick 中以 223.58s PASS，且后续 behavior wrapper 已在 360 秒
outer containment 内定向 PASS。FAIL 是
`test_behavior_suites.RepositoryBehaviorSuites.test_root_quick_healthcheck`，其日志尾明确记录
`verification-gate-selftest` 超过 300s，另显示 `skill-capability-selftest` FAIL。两项均保留为 Windows
SafeNet 字节保护下普通入口的中间嵌套扫描/调度超时证据，不作为功能 PASS；官方
`py -3 scripts/run_all_checks_protected.py --mode full-install --format json --summary-only --progress never`
使用 600s 默认 timeout；最终实跑 105 个顶层检查，104 PASS、1 个平台 SKIP、0 FAIL，整体状态 PASS。

第一次 protected full 实跑共 110 项：104 PASS、5 FAIL、1 SKIP。五项失败全部是重构后仍连接旧架构的 runner：`session-summary-selftest`、`task-context-unique-id-selftest`、`codexmgr-delegation-contract-selftest`、`delegation-retirement-contract-selftest`、`agent-friendly-project-starter-selftest`。它们分别加载已删 Supervisor session summary、调用与 Direct 零 task-id 冲突的 `allocate_task_no`、读取已删 command/Habit registry、要求退役 delegation 脚本继续存在，或读取已删 prompt pack；现已通过删除旧 runner/接线、迁移保留能力到 canonical runtime tests 和增加负向残留守卫修复。这不是保留确定性能力的功能回归。随后一次 105 项候选 full-install 及其后续定向复验先后暴露 Verification 根 wrapper 仍期望旧的 1 个 Host Review case，以及 timeout-tree/leader-first 两个进程树时限用例复用累积 Dirty fixture；计数已同步为当前 12 cases，timeout-tree 与 leader-first 改用各自最小 Git fixture，产品 0.3 秒 deadline、10 秒 elapsed 断言、20 秒 outer containment 和逃逸 marker 检查均未放宽。完整 Verification Gate 根入口随后 PASS，最终 full-install 为 104 PASS、1 平台 SKIP、0 FAIL。
