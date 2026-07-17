# Wuyong Skill Cluster

Wuyong Skill Cluster turns this repository from two execution habits into a small operating system for local skill work, evidence handling, knowledge routing, prompt rendering, synthetic profiles, deterministic selftests, and CI healthchecks.

Current default architecture is native-first and risk-driven: ordinary work uses a lightweight in-memory slice and Direct Execution; only explicit/long/resumable work enters Managed Workflow and its persisted control plane.

V8.5 slot 合同以 `completed|failed|closed|cancelled|cleaned` 为可释放 slot 的事件；`stale` 只表示宿主观察失鲜，必须先 cleanup 或 reattach，不能直接释放 slot。每次 refill 派发同时绑定唯一 `assignment_id` 与真实 `runtime_agent_id` / `spawn_call_id`，并把 ready、inflight、awaiting-result 分开记账。

## V8.0 Skill 边界

当前 Codex 可发现的 repo-managed Skill 为 8 个。集群只有一个公开任务入口 `wuyong-task-wizard` 和三个显式 modifier：`wuyong-workflow-runtime`、`wuyong-habit-ultra`、`wuyong-loop-task`。普通任务使用 native Codex Direct Execution，不强制 workflow、task context 或 runtime artifact；显式 workflow/loop、多阶段长任务和恢复任务才进入 Managed Workflow。canonical `wuyong-habit` 是唯一 profile authority，Ultra target 8、effective 0..8。

V8.4 provider architecture 以 native Codex 为默认方法执行者；Superpowers 默认禁用、安装可选，仅显式选择时进入 adapter/trust/MethodInvocation，失败时默认 native fallback。Wuyong Verification Gate 始终拥有完成权限。普通 final-goal route 仅在需要时获得有界恢复状态机；CLI-Anything 与 Ralph Loop 继续保持各自的 no-vendor、identity 和 sandbox 边界。

V8.5 将 Habit Agent Pool Continuity 收口为事件驱动 slot refill：任一 agent 进入终态后立即重扫 ready queue，不等待整批或 wave 结束；优先通过 `followup_task` 复用已结束的 agent thread，复用不可用时才调用 `spawn_agent`。只要 ready independent work 仍存在且没有合法 Downshift 原因，active pool 就维持 effective target。宿主支持模型路由时，复杂协调/验证优先 `gpt-5.6`，轻量只读扫描可用 `gpt-5.6-terra`；模型路由延迟不能成为 refill barrier。

## Cluster Rules

- Only local skill source directories named `wuyong-*` belong in this repository.
- Third-party skills are never vendored here; audits record links, observations, and adoption notes only.
- The only public task execution entry is `wuyong-task-wizard`. Workflow-runtime, habit-ultra, and loop-task are the three explicit modifiers; all normalize into the wizard lifecycle. Business/code/version/test skills remain discoverable domain or support skills, while habit/task-context/foundation/runtime-execution live under internal modules.
- Understand-Anything is no-vendor external inspiration only. The cluster may record adoption notes and generic graph ideas, but must not install, call, copy, vendor, wrap or treat it as a source-of-truth runtime.
- Non-skill upstream projects belong in `external-projects/`; they store metadata and adoption policy only, never third-party source.
- Every local skill must have `SKILL.md`, `VERSION`, and an entry in the fenced JSON registry in `wuyong-skill-versions.md`.
- Raw evidence belongs in an artifact directory or user-specified evidence path. Markdown context should contain summaries and manifests, not raw logs or binary dumps.
- In playdown mode, `ARTIFACT_ROOT` is the preferred raw evidence sink; `CONTEXT_ROOT` stays Markdown-only.
- Observational context compression classifies content before model intake, may write compressed Markdown, indexes, ledgers and summaries into `CONTEXT_ROOT`, but raw terminal / worker / test output remains in `ARTIFACT_ROOT`.
- High-risk or critical content, including diffs, interfaces, protocol fields, database fields, configs, business rules, test assertions, security policy, review evidence and project-specific business chains, must not be replaced by ordinary summaries; use indexes plus artifact/source recall.
- Multi-agent shared context belongs under `TASK_CONTEXT_ROOT/shared-memory/` as summaries, indexes, manifests, links and metadata only. Raw evidence still belongs in `ARTIFACT_ROOT`.
- RTK-inspired observation helpers are internal Runtime Output Sync / Evidence Guardian / Task Context support only. Gain reads metadata events only, rewrite planning is suggest-only, and the observe wrapper is explicit-only under Policy Decision / Resume Gate. No RTK hook install, telemetry, default auto rewrite or Rust CLI product shape is adopted.
- Wizard activation latches for the current Codex process until explicit exit. Direct Execution does not require a habit cohort or runtime status artifact. When a Managed Workflow or explicit habit modifier activates delegation, canonical `wuyong-habit` resolves lite/full/ultra, cleans visible habit-managed runtime subagents from the prior segment and materializes the current slice's fresh cohort. Agent terminal events immediately release and refill individual slots; they do not wait for a cohort barrier.
- Adaptive concurrency is a contract/gate planner, not an old control plane. Ultra has an explicit ceiling: declared/concurrent/refill target 8 and effective range 0..8; every profile still requires finite, conflict-free, capacity-bounded waves. Within the active wave, keep the pool at effective target while ready independent work remains, preferring thread reuse before a fresh spawn.
- All user-visible generated output must be Simplified Chinese unless a proper noun or fidelity-preserving literal text must remain in its original form. This applies to menus, status sections, progress updates, reports and final answers.
- Runtime Output Sync writes raw evidence / full output to `ARTIFACT_ROOT` and compressed observations, ledgers, summaries, manifests and links to `CONTEXT_ROOT`. Knowledge defaults to a `CONTEXT_ROOT` proposal artifact; `KNOWLEDGE_ROOT` receives proposal index / metadata only when authorized and remains proposal-first.
- Commit / push / publish in wizard mode requires a Publish Package Gate. An explicit user instruction to commit, push, or commit-and-push counts as authorization for the named action(s); ask again only when scope, package contents, or action boundaries are unclear. Raw `ARTIFACT_ROOT` evidence is not automatically committed.
- Stable knowledge should be proposed before being written into a long-term knowledge base unless a stronger skill or user instruction explicitly enables direct writes.

## Unified Public Entry

Public entry:
- `wuyong-task-wizard`

Internal modules:
- task context
- context budgeter
- runtime foundation
- runtime trace
- policy enforcer
- verification orchestrator
- change impact reviewer
- ci adapter
- environment doctor
- legacy bridge/broker compatibility records (not active execution routes)
- slice contract
- habit lite/full
- frontend business map
- correction memory
- bugfix discipline
- diagnose loop
- tdd slice
- operation guardrails
- task playdown
- external reference intake
- evidence guardian
- knowledge distiller
- closeout sync


## Control Plane

The control plane makes the cluster more observable and enforceable without turning every wizard startup into a large context load.

P0 internal support modules:

- `wuyong-slice-contract`: defines one-primary-goal / one-primary-output slice contracts, allowed/no-touch boundaries, change budget, verification command and status advancement rules. It is internal and not a public route.
- `wuyong-runtime-trace`: records tools_used, commands_run, files_read, files_written, agent_evidence, route_skill_evidence, policy_decisions, verification_evidence, claim_evidence_map and context compression / recall metadata events. It links raw evidence but does not record raw payload.
- `wuyong-policy-enforcer`: ordinary repo engineering requests receive an implicit allow; only high-risk boundaries expose needs_user_decision/block.
- `wuyong-context-budgeter`: controls minimal resume bootstrap, on-demand loading and `Context Load Plan` generation. `$wuyong-task-wizard 123456` defaults to HOT-only bootstrap plus COLD index, and does not load raw evidence, full task-kb, all history runs, self-improving COLD archive or all skill docs.
- `wuyong-verification-orchestrator`: emits Verification Gate, acceptance_matrix and completion_decision before any completed claim.

P1/P2 internal support modules:

- `wuyong-change-impact-reviewer`: used when there is a diff and a Change Impact Report is required.
- `wuyong-external-reference-intake`: used when external articles, PDFs, webpages, GitHub README files, papers, reports or third-party skill/tool descriptions need no-vendor Source Card, Claim Map, Adoption Matrix and local adoption decision. It is internal, not a public entry, and does not add a task-wizard public route.
- `wuyong-business-map`: discoverable business map / business knowledge graph skill for business knowledge base maintenance, default public web research, source registry, claim-source mapping, ontology, graph build/validation, verification gaps, evidence-to-knowledge translation and document generation. It remains proposal-first by default, only uses public accessible sources under source registry rules, and does not install, call, copy or vendor Understand-Anything.
- 事实类写作：不属于 aiskill execution-support skill；由 task-wizard 识别 `writing.factual` 后 handoff 给外部 `writer-system` / `Factual Writing Engine`，不新增公开入口。
- `wuyong-chrome-access`: internal foreground ordinary Chrome adapter，由 task-wizard / workflow-runtime optional route 按需加载。它只控制用户可见的普通 Chrome 窗口，使用当前登录态访问用户授权 URL / domain；credential-sensitive read 默认只能输出 redacted metadata / presence / hash。它不是 browser control-plane，不提供 HTTP server、browser UI、旧 Supervisor worker control plane、commit 或 push。
- `wuyong-runtime-foundation`: V8.0 shared runtime foundation layer. It provides runtime core, spawn driver, worktree adapter, agent result cache and runner primitives for wizard / habit / playdown / workflow / code-map / codereview. It is not a public route and does not restore old Supervisor / broker / bridge / worktree scheduler.
- `wuyong-workflow-runtime`: public Managed Workflow modifier. Direct Execution does not load it; explicit/long/resume/loop routes return `control-only|contract-required|full-runtime|blocked`. It consumes internal foundation primitives and can only produce a completion candidate for Verification Gate.
- `wuyong-runtime-execution`: internal Runtime Execution module. It receives workflow-runtime `work_unit` records after decomposition, calls `aiskill.runtime_bridge.execute(work_unit)`, executes real process / command / API / workflow / UI-backend observation adapters, writes raw evidence to ARTIFACT_ROOT, and returns `success`、`state_change`、`observation`、`evidence` for workflow-runtime and Verification Gate. It does not plan, schedule, spawn agents, commit, push, replace workflow-runtime, or mark done without independent verifier evidence.
- `wuyong-loop-task`: public bounded-loop modifier. Direct calls normalize to the wizard; it creates bounded discovery/delivery/verification/persistence/scheduling contracts and maker/checker handoff, but no independent runner/lifecycle/background scheduler.
- `wuyong-external-capability-adapter`: explicit-only provider bridge. Native routes do not load it. It emits provider-neutral MethodInvocation v2, reads legacy v1, and uses native fallback unless the user made provider availability a strict requirement.
- autonomous recovery v2: `wuyong-workflow-runtime` uses `autonomous_dispatcher.py` as the canonical foreground dispatcher from Wizard admission to persisted attempt/result/reconciliation state. Admission and signed evidence bind implementation root/cwd plus absolute executable identity/hash; Windows uses a trusted-wrapper Job Object and POSIX cleans a dedicated process group on every return path. The state-machine ceiling is 10, no-progress circuit is 2, same-failure circuit is 3, unknown outcomes require action-bound reconciliation, and Verification Gate alone may close `verified_done`. Contract admission is not end-to-end runtime availability: the bundled producer remains `host_capability_required` until trusted token/cost telemetry is bound, and behavior writes additionally require a trusted workspace diff provider.
- CLI-Anything runtime use is lazy and quarantined. Canonical provider identity、explicit target、realpath/cwd/allowed paths、structured argv、environment allowlist、timeout、host-pinned verifier 与 postcondition 都是必要条件；此外还必须由宿主提供可证明的内核沙箱 backend。当前 production backend 不存在，所以执行状态是 `host_capability_required`，CLI exit 0 仍最多只是 evidence。
- `wuyong-ci-adapter`: used when CI, test, lint, typecheck or build commands need discovery or failure mapping.
- `wuyong-environment-doctor`: used when CI or diagnosis indicates environment blockers.
- `wuyong-codereview`: used when a diff, PR, branch or commit needs senior global code review with Code Map Preflight, Knowledge Preflight, impact-chain evidence, Fresh Context Review, Security Review Trigger handoff and proposal-only knowledge contribution.
- V8.0 runtime-foundation optional route: under internal route templates such as `code-analysis` or `large-playdown`, task-wizard may route to playdown / habit / runtime foundation / workflow-runtime / verification / change-impact review / closeout. The worktree adapter is a Git isolation adapter, not a scheduler; spawn driver is an agent delegation adapter, not an OS worker pool. Missing authorization leaves the route blocked / needs_user_decision and limited to plan / scan / report.

## V8.0 Runtime Foundation Layer

Purpose: provide shared deterministic runtime infrastructure for aiskill without restoring the old Supervisor / broker / bridge / worktree control plane.

Components:

- runtime core: run/slice/wave/work_unit state machine, event log, context-safe manifest, artifact routing and verification gate linkage. It is not an arbitrary shell control plane.
- spawn driver: feature-gated agent delegation adapter that emits spawn requests and prompt packets. It is not an OS worker pool and cannot fabricate agent evidence.
- worktree adapter: feature-gated Git isolation adapter for read-only branch / commit / tag / PR / commit range scans and gated candidate patch isolation. It is not the old worktree scheduler.
- readonly-scan is policy-level read-only: foundation and callers commit not to modify target source, auto merge, commit or push. A Git worktree is not an OS-level immutable sandbox and does not isolate databases, processes, ports, environment variables, credentials or global caches; stronger isolation needs a separate sandbox / container gate.
- agent result cache: SQLite-backed evidence input cache for worker/verifier results. It is not a verification result and cannot directly mean done / verified / ready to publish.
- runner primitives: fixed deterministic workflow building blocks such as sequential_pipeline, fan_out, barrier_join, commit_range_scan, branch_matrix_scan, cache_lookup, worktree_prepare, synthesize and closeout. They do not run AI-generated arbitrary scripts by default.

Consumers:

- task-wizard lazy-loads foundation when a route needs runtime state, resume, agent evidence, worktree scan, cache lookup, primitive plan, readonly ref analysis or project-local runtime initialization.
- habit keeps canonical profile resolution and adaptive concurrency, then uses spawn driver for real delegation.
- playdown remains sequential by default and expresses its pipeline through fixed primitives.
- workflow-runtime becomes the advanced dynamic orchestration facade and consumes foundation for runner duties.
- chrome-access can feed workflow-runtime only through explicit chrome access contracts, artifact links, redacted credential metadata, visible-text summaries and download manifests. It never sends raw credential values to workers or workflow prompts; v0.2 worker sanitizer and artifact root guard must remain active.
- wuyong-workflow-runtime v0.3 adds deterministic workflow orchestration around foundation CLI: contract validation, primitive planning, host-mediated worker prompt emission, verifier wave, synthesis and closeout.
- wuyong-workflow-runtime v0.4 adds a pattern compiler from active slice / readonly ref analysis refs / external work_units to Workflow Runtime Contract; it remains an orchestration facade and does not own the lower-level runner.
- wuyong-workflow-runtime v0.5 adds finding-level verification, evidence ledger, conflict matrix, finding dedupe and stricter synthesis / closeout while still consuming foundation CLI for runner, spawn and cache duties.
- wuyong-workflow-runtime v0.6 adds host delegation packet, result intake manifest, workflow status / next-action, closeout finding gate and cross-work-unit dedupe policy; it still does not own spawn/cache/worktree execution.
- wuyong-workflow-runtime v0.7 adds generic readonly ref matrix, ref cache manifest, read-only worktree plan and ref history synthesis for commit / branch / ref analysis.
- wuyong-workflow-runtime v0.8 adds a generic host-mediated multi-wave loop planner with loop policy, iteration ledger, loop delegation packet, result intake and context-safe loop summary. It remains an orchestration facade and does not execute shell / test / fix, spawn agents or own the foundation runner.
- wuyong-workflow-runtime v0.9 adds artifact index, workflow audit, resume packet, safe state repair and checkpoint summary for long-running workflow recovery. These artifacts are context-safe continuation aids only; they do not execute workflow, fabricate evidence or replace Verification Gate.
- wuyong-workflow-runtime v1.0 adds wizard route UX bridge from active Slice Contract / intent to route packet、pattern recommendation、compile-from-wizard、run-dry packet 和 resume-from-wizard summary. v1.0 final hardening keeps the same version line while adding foundation preflight for run-dry、artifact root output guard、route packet provided inputs、route id input hash、`branch_inference_status`、`wizard_next_action_record`、metadata / CLI guard 和 release readiness selftest. It preserves the no-menu task-wizard public entry and does not create a public workflow menu entry.
- wuyong-workflow-runtime v1.1 adds explicit auto workflow mode for explicit workflow skill / route only. `workflowd.py` is project-local and writes state under ARTIFACT_ROOT; it does not restore old Supervisor / broker / bridge, HTTP server, browser UI, tmux worker pool, worktree scheduler, commit or push. `auto_agent_driver.py` defaults to read-only and returns `host_capability_required` when no real backend is available. Write automation is `managed-auto-within-contract` only after allowed_files、no_touch、verification_command、Policy Decision 和 Verification Gate constraints; workflow done still requires Verification Gate evidence.
- wuyong-workflow-runtime v1.3-compatible autonomous recovery v2 is additive through `autonomous_dispatcher.py`, `autonomous_workflow_bridge.py` and `autonomous_loop.py`: it defines a 10-attempt ceiling with Slice/Policy/Oracle/Verifier/action binding, circuit breakers and unknown-outcome reconciliation. The bundled producer is verification-only and reports `host_capability_required` for complete multi-round execution; behavior-write evidence is blocked until a trusted workspace diff provider exists. The protected v1 bridge and its release-readiness contract remain compatibility classifiers; no background daemon, Git/publish authority, credential mutation or completion authority is added.
- code-map / codereview use read-only worktree scan and cache for branch / commit / PR / commit range analysis.

Non-goals:

- no old Supervisor
- no broker
- no bridge
- no tmux worker pool
- no browser control plane
- no default external-agent-driver
- no worker commit / push
- no force push

Artifact / context policy:

- project-local foundation code root is `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/`.
- raw runtime artifacts are under `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/`.
- raw evidence, raw worker results, raw logs, test output and large JSON dumps do not go into Markdown-only context or `codex_context`.

readonly ref analysis example route:

- enter through task-wizard `code-analysis` route template.
- use profile `project-ref-analysis`.
- materialize `commit_range_scan` or `branch_matrix_scan` primitives.
- use worktree adapter read-only mode or lightweight git diff/show mode.
- cache findings as evidence input, then pass high-risk claims through evidence links and Verification Gate.

Internal deterministic quality gates:

- Communication Artifact Gate keeps status, handoff, report, review request and closeout artifacts short, evidenced and reviewable; raw AI longform is compressed or linked, not pasted into Markdown context.
- Human Ownership Gate protects commit / push / publish by requiring a human owner to explain the diff, verification, risks and rollback / next step.
- Security Review Trigger detects auth, permission, token, sanitizer, parser, regex, crypto, webhook, OAuth, JWT, RBAC and admin-risk diffs and routes them to security / negative-test review.
- Test Oracle Contract requires acceptance criteria and task-specific edge / negative / regression cases before implementation; waivers stay explicit and unverified.
- Fresh Context Review makes reviewer prompts use fresh-minimal context and excludes full chat history, worker reasoning, raw logs unless needed and unreviewed AI longform.
- Runtime Observation Contract allows read-only observation with redaction and artifact routing, while blocking write credentials and mutating observations.

Lazy-load rule: blank `$wuyong-task-wizard` startup must not mark all control plane skills as `used`. Active Route Skills may only list skills needed by the current route / phase; `used` requires evidence, and unused control plane skills are `conditional-pending` or `not-applicable`.

Deterministic gate modules are the source for code-enforceable rules: `scripts/habit_gate.py`, `scripts/command_guard_engine.py`, `scripts/wuyong_route_engine.py`, `scripts/policy_decision_engine.py`, `scripts/path_boundary.py`, `scripts/verification_gate.py`, `scripts/communication_artifact_gate.py`, `scripts/human_ownership_gate.py`, `scripts/security_review_trigger.py`, `scripts/test_oracle_contract.py`, `scripts/runtime_observation_contract.py`, `scripts/aiskill_effectiveness_metrics.py`, `wuyong-task-wizard/supervisor/protocol.py`, `wuyong-task-wizard/supervisor/session_summary.py`, and `wuyong-task-wizard/supervisor/safety.py`. Markdown cluster docs explain the contract and fallback behavior; they are not the only execution source.

## Orphan Codex Takeover

The public wizard can take over an existing project with unknown prior Codex activity by freezing state, reconstructing intent, producing a takeover report, and asking the user to choose the next safe action.

## Conditional Closeout Sync

Internal capability:
- wuyong-closeout-sync

Public entry remains:
- wuyong-task-wizard

Closeout sync adapts neat-freak style end-of-session cleanup into Wuyong's context/artifact/knowledge split. It is loaded only for persisted Managed Workflow, publish or knowledge routes; ordinary Direct Execution closes through Verification Gate without a closeout artifact.

## Correction Memory

Internal capability:
- wuyong-correction-memory

Public entry remains:
- wuyong-task-wizard

Correction memory is the self-improving record entry for Wuyong's root layout, knowledge routing and closeout confirmation model. It captures user corrections, sanitized command/tool errors, feature requests and task reflections under `TASK_CONTEXT_ROOT/self-improving/`; task-wizard preflight loads only HOT memory, matching WARM project/domain memory, recent high-priority corrections and unresolved errors. Promotion remains proposal-first through confirmed closeout gates. When a correction exposes a `wuyong-*` skill, prompt pack, routing matrix, capability metadata or selftest defect, it must output an Aiskill Update Suggestion so the user can decide whether to update `aiskill`. Users do not need to select this internal skill by name.

## External Reference Intake

Internal capability:
- wuyong-external-reference-intake

Public entry remains:
- wuyong-task-wizard

External reference intake turns outside articles, PDFs, webpages, GitHub README files, papers, reports and third-party skill / tool descriptions into no-vendor adoption records. Its required outputs are Source Card, Claim Map, Adoption Matrix, No-Vendor Decision and any Knowledge / Skill Update Proposal.

Cluster boundary:

- source metadata, compressed summaries, claim maps and adoption / rejection decisions may be stored in Markdown.
- article full text, screenshots, raw PDF text, third-party source, templates, installers, wrappers, hooks, plugin metadata and binary assets are not copied into this repository.
- external network access, external tool installation and verified knowledge promotion require separate authorization and gates.
- it does not create an additional public route and does not require users to remember its name.

## Observational Context Compression

Local capability:
- `scripts/context_observation_compressor.py`
- `scripts/context_observation_intake.py`
- `scripts/context_observation_gain.py`
- `scripts/observation_rewrite_plan.py`
- `scripts/wuyong_observe.py`
- `templates/context-compression-rule/`

External inspiration:
- TACO, recorded in `external-projects/taco-observational-context-compression.md`
- Upstream audit: `upstream-audits/taco-observational-context-compression.md`
- RTK CLI output compression, recorded in `external-projects/rtk-cli-output-compression.md`
- Upstream audit: `upstream-audits/rtk-cli-output-compression.md`

This is aiskill-native and no-vendor. It adopts TACO's core concepts: safe filter chain, `CompressionRule` schema, seed rules, confidence / complaint counters, explicit `need_full_output` feedback, `uncovered_big_output` signal and metadata-only event logs. It adopts only the RTK-inspired command-output-before-context pattern, artifact full-output recovery, metadata-only gain summary, conservative suggest-mode planner, and explicit wrapper.

Cluster behavior:

- raw evidence remains in `ARTIFACT_ROOT`.
- `CONTEXT_ROOT` receives compressed Markdown observations, runtime ledgers, summaries, manifests and artifact links only.
- every observation records `content_type`, `risk_level`, `compression_status`, `artifact_link` / `source_reference` and recall metadata.
- low-risk content can be compressed; medium-risk content can be structured with links; high / critical content is indexed without ordinary summary replacement.
- compression is not deletion.
- gain reports read local event metadata only; they do not network, upload telemetry, or read raw evidence for normal governance reporting.
- rewrite planner output is suggest-only and cannot execute, patch shell profiles, install hooks, or auto-apply wrapper rewrites.
- `wuyong_observe.py` can run only when explicitly invoked by the user or a policy-approved caller after Policy Decision / Resume Gate checks.
- RTK hook install, telemetry, default auto rewrite and Rust CLI product shape are intentionally not adopted.
- detected errors, traceback, stderr/stdout fidelity, exit code and full-output recovery are preserved before token saving.
- stable reusable rules become proposals, not direct `KNOWLEDGE_ROOT` writes, unless the user authorizes persistence.

## Context Intelligence Boundaries

Context Intelligence is internal to the existing `wuyong-task-wizard` control plane. It does not create a new public skill name, public route or user workflow.

Responsibilities:

- `wuyong-task-wizard`: keeps the single public entry, prints Context Budget / Context Compression status, and orchestrates resume / preflight / playdown without making users choose internal skills.
- `wuyong-task-context`: owns task numbers, resume records and `TASK_CONTEXT_ROOT/shared-memory/`; shared-memory holds `index.jsonl`, `context-items.jsonl`, `agent-findings.jsonl`, `recall-requests.jsonl`, `compression-events.jsonl`, `dedupe-index.json`, `hot.md`, `warm.md` and `cold-manifest.json`.
- `wuyong-context-budgeter`: reads shared-memory summaries and context-policy profiles to produce `Context Load Plan` with `hot_loaded`, `warm_loaded`, `cold_index_only`, `delayed_artifacts`, `forbidden_summary_items`, `recall_available`, `recall_required_before_final` and `risk_notes`.
- `scripts/context_intelligence_runtime.py`: internal glue for wizard / playdown / closeout preflight, agent-start and closeout summaries; it is not a public user entry.
- `wuyong-runtime-trace`: records context compression, indexing, recall, shared-memory dedupe and agent context reuse as metadata-only events.
- `wuyong-evidence-guardian`: runs Evidence Compression Gate; summary-only high-risk claims, missing raw links and forbidden compression violations fail the gate.
- `wuyong-correction-memory`: writes proposal-only corrections / feature requests when compression, recall, dedupe or resume loading fails; it does not directly edit `AGENTS.md` or `SKILL.md`.
- `wuyong-closeout-sync`: reports new corrections, suggested AGENTS / SKILL proposals, CompressionRule proposals and context-budgeter strategy adjustments during closeout.

## Task Context

Internal capability:
- wuyong-task-context
- wuyong-context-budgeter

Public entry remains:
- wuyong-task-wizard

Task context assigns global 6 digit task numbers, maintains task-record / run-record / resume-card, creates task-kb under CONTEXT_ROOT, records route skill state and correction memory state, prints closeout footers, and handles lease-aware resume from `使用 $wuyong-task-wizard 123456`.

Resume is intentionally lightweight: task context returns roots, effective_config, resume_load_plan and a self-improving preflight summary; context budgeter keeps raw evidence, full task-kb, all history runs, self-improving COLD archive and all skill docs deferred by default.

It is an internal support module. It is not an additional public route and users do not choose it by name.

## Codex Bridge

Internal capability:

Task execution public entry remains:
- wuyong-task-wizard

Codex bridge is a standalone / internal communication helper for two or a few already-running Codex processes. It uses the task-context root and local SQLite files under `TASK_CONTEXT_ROOT/bridge/` to provide 6 digit `agent_no`, `room_no`, message, listen, send, reply and sync.

It is L0 bridge-lite, not task orchestration. It does not assign tasks, does not manage worktrees, does not control terminals and does not judge completion. It does not replace `wuyong-task-playdown`, and does not replace task-context lease or resume rules. A bridge message is not execution authorization; file writes, shell, git, browser, tmux, context write, knowledge write and lease takeover still require `wuyong-policy-enforcer`.

It does not add a task-wizard public route. Users activate it only when they specifically want independent Codex processes to communicate:

```text
```

## Agent Broker

Internal capability:

Task execution public entry remains:
- wuyong-task-wizard

Agent broker is the legacy L1 internal support layer for multiple already-running Codex / agent workers. It manages local agent registry, heartbeat, task queue, lease, assignment, result collection, reviewer assignment and broker closeout under `TASK_CONTEXT_ROOT/broker/`. V7.3 adaptive concurrency does not restore this broker path as the active runtime scheduler; it only records planner metadata and bounded wave intent for habit/codexmgr review.





No `-s` / `--supervisor` means non-supervisor mode: `supervisor_requested=false`, `worker_mode_required=false`, `worker_cohort_required=false`, `supervisor_worker_mode=not-required`, and `supervisor_worker_gate_status=not-required`. Do not infer or auto-upgrade to Supervisor mode from task size, `large-playdown` route, playdown, previous context, or internal decomposition; task size only chooses the ordinary wizard route, habit mode, playdown plan/full execution, or a recommendation to restart with `-s` / `--supervisor`.


Broker validation includes a single-task dry-run, SQLite robustness dry-run and a parallel dry-run:

```bash
python3 scripts/run_agent_broker_selftest.py
python3 scripts/run_broker_sqlite_robustness_selftest.py
python3 scripts/run_parallel_broker_flow_selftest.py
```

The parallel dry-run uses a temporary `TASK_CONTEXT_ROOT` and synthetic fixtures to validate L1 broker concurrent state flow only. It does not implement L2 worktree orchestration, does not start real Codex, does not control tmux, and does not commit or push.

It does not add a task-wizard public route and does not change the no-menu public entry model.

## Worktree Orchestrator

V8.0 note: this historical section is superseded for active runtime design by `wuyong-runtime-foundation.worktree-adapter`. The new adapter is Git isolation only, not a scheduler, not broker / bridge integration, not tmux worker control, and not a worker commit / push path.

Internal capability:

Task execution public entry remains:
- wuyong-task-wizard

Worktree orchestrator is the L2 internal support layer for binding broker tasks to worktree / branch / validation / diff summary / PR draft state. It does not replace L0 bridge, L1 broker, playdown or task-wizard.

Phase 2 connects broker task result and reviewer decision to the PR summary draft. Accepted review is not enough for readiness: validation must pass, a diff must exist, and no allowed-path or no-touch violation may be present. Rejected review becomes `not_ready`, blocked review becomes `blocked`, and missing broker review becomes `unverified`.

Phase 3A adds a repo authorization gate dry-run. A real business repo worktree requires an authorization JSON that confirms repo root, worktree root, allowed paths, no-touch paths, branch prefixes, validation commands and publish policy. `dry_run_only` authorization is limited to synthetic selftests; non-synthetic worktree creation without authorization is blocked.

Phase 3B adds a read-only repo scan gate. It reports git status, governance files, path policy, validation command status, worktree root readiness and redacted secret-risk counts. It does not create worktrees, write repo files, commit, push or create PRs; `ready_for_authorized_worktree` is only a readiness signal for a later authorization gate.

Phase 3C adds authorized worktree creation protocol. `read_only_authorized` is blocked from creation; `write_authorized` plus a matching `ready_for_authorized_worktree` report is required before synthetic authorized worktree binding. Branch collision, invalid prefix, allowed-path escape, no-touch conflict, dangerous validation command and aiskill repo are blocked.



Phase 1 is local deterministic dry-run only:

```bash
python3 scripts/run_worktree_orchestrator_selftest.py
python3 scripts/run_worktree_authorization_gate_selftest.py
python3 scripts/run_worktree_readonly_repo_scan_selftest.py
python3 scripts/run_worktree_authorized_create_selftest.py
python3 scripts/run_task_wizard_parallel_route_selftest.py
```

The selftests create tempfile synthetic git repos and synthetic git worktrees, bind `task_id -> worktree_path -> branch -> agent_no -> validation -> diff summary`, render worker / reviewer prompts, read dry-run broker review state, generate PR summary drafts, verify repo authorization preflight gates, run read-only repo scan readiness reports, and verify authorized worktree creation protocol. They do not access real business projects, do not create real PRs, do not start Codex, do not control tmux, and do not commit or push outside synthetic tempfile repos.

It does not add a task-wizard public route and does not change the no-menu public entry model.

## Root Storage Layout

CONTEXT_ROOT and ARTIFACT_ROOT use project_slug / task_id / run_id.
KNOWLEDGE_ROOT follows its own README / AGENTS when available.

Wizard detects existing governance before writes. Existing context can be migrated only through a non-destructive migration proposal and numbered user confirmation; empty artifact roots can be initialized only after confirmation.

## Canonical Internal Skill Coverage

Public entry:
- wuyong-task-wizard

Canonical internal coverage is documented in:
- wuyong-task-wizard/references/internal-skill-coverage.md

## v0.2 Skill Groups

Execution modes:

- `wuyong-task-wizard`: interactive task entry wizard.
- `wuyong-task-context`: internal task number and resume manager for wizard.
- `wuyong-context-budgeter`: internal resume budget controller and on-demand load planner.
- `wuyong-runtime-trace`: internal runtime observation and claim evidence map.
- `wuyong-policy-enforcer`: internal allow / block / needs_user_decision gate before risky actions.
- `wuyong-verification-orchestrator`: internal acceptance matrix and completion decision gate.
- `wuyong-habit`: canonical habit execution contract with lite / full / ultra profiles.
- `wuyong-habit-lite`: compatibility entry for `wuyong-habit` + `profile=lite`.
- `wuyong-habit-full`: compatibility entry for `wuyong-habit` + `profile=full`.
- `wuyong-habit-ultra`: public modifier for canonical `wuyong-habit + profile=ultra`; declared/concurrent/refill target 8, effective range 0..8, mandatory Downshift/Refill evidence.
- `wuyong-task-playdown`: recovery-aware serial task orchestration.

Cluster support skills:

- `wuyong-skill-auditor`: audits local or upstream skills against this repository's rules.
- `wuyong-hmex-intake`: converts loose requests into Human/Machine/Evidence/eXception intake cards.
- `wuyong-knowledge-router`: decides whether findings belong in context, artifacts, or knowledge proposals.
- `wuyong-code-map`：通用系统代码地图能力，定义节点、边、证据、置信度、业务行为链路、架构依赖、代码评审查询协议和运行证据链；不绑定具体项目。V0.3 中作为 `wuyong-codereview` 的可选事实源和影响面输入，不作为 finding 判定器。V0.4 增加项目 `.code-map` 实例协议、授权模型、只读扫描计划和 diff-to-node 候选映射；V0.5 增加 scan-plan 到最小 code-map graph / JSONL / SQLite 的构建器；V0.6 增加授权扫描结果、结构提取、structure-result 图谱构建、图谱审查、新鲜度 / 增量 / diff overlay、静态 explorer/dashboard/guided tour/share pack。候选默认未验证，不扫描未授权真实项目，不写真实 `.code-map`。前端控件语义和点击路径由内部模块 `wuyong-frontend-business-map` 作为 adapter 产出候选输入。
- `wuyong-testcase-normalizer`: normalizes bug reports, fixtures, and reproduction notes into test cases.
- `wuyong-interface-designer`: designs API, CLI, file, data, and UI contracts before implementation.
- `wuyong-vertical-slice-planner`: breaks broad work into thin, verifiable vertical slices.
- `wuyong-evidence-guardian`: maintains evidence manifests and separates `ARTIFACT_ROOT` raw evidence from Markdown summaries.
- `wuyong-business-map`: root business map / business knowledge graph skill with public web research allowed by default for public sources; it governs source registry, claim-source mapping, ontology, graph validation, verification gaps, evidence translation and document generation under proposal-first and no-vendor Understand-Anything boundaries.
- `wuyong-frontend-business-map`: internal frontend adapter/modeler routed by `wuyong-business-map` or `wuyong-task-wizard`; it turns frontend source, business background, control semantics, manual/testcase mapping, and click path models into business-map / code-map-consumable candidates.
- `wuyong-correction-memory`: internal self-improving memory capability for corrections, sanitized errors, feature requests, reflections, repeat mistake avoidance, HOT/WARM/COLD preflight recall, postflight learning summary, and closeout promotion proposals.
- `wuyong-task-context`: internal context manager for global task numbers, resume index, task-kb, lease and closeout footer.
- `wuyong-change-impact-reviewer`: internal diff impact report and rollback plan generator.
- `wuyong-ci-adapter`: internal CI, test, lint, typecheck and build command discovery and failure mapping.
- `wuyong-environment-doctor`: internal dependency, runtime, sandbox and service startup diagnosis.
- `wuyong-codereview`: internal senior global code review skill for diff, PR, branch or commit review with Code Map Preflight, Knowledge Preflight, impact chains, Fresh Context Review, Security Review Trigger handoff and proposal-only knowledge contribution.

Execution support skills:

- `wuyong-tdd-slice`: runs one vertical slice through red-green-refactor, evidence, and handoff.
- `wuyong-diagnose-loop`: diagnoses failures through reproduce, minimize, hypothesize, instrument, fix, and regress.
- `wuyong-operation-guardrails`: reviews git/path/shell operations before execution.
- `wuyong-knowledge-distiller`: distills stable conclusions into knowledge update proposals.
- `wuyong-bugfix-discipline`: routes bug fixes through clarification, reproduction, minimal changes, tests, evidence, and handoff.
- `wuyong-closeout-sync`: runs for persisted Managed Workflow or publish/knowledge closeout; ordinary Direct Execution does not require a closeout artifact.
- `wuyong-correction-memory`: captures correction/error/feature/reflection candidates during wizard interaction and recalls relevant HOT/WARM memory before planning, execution, verification, and closeout.

## Bug Fix Discipline

`wuyong-bugfix-discipline` adapts Karpathy-inspired coding discipline into Wuyong bug fixing:
- clarify before fixing
- reproduce before changing
- minimal surgical diff
- no speculative abstraction
- test/verification first
- evidence and knowledge proposal after fix

## Default v0.2 Flow

1. Intake with `wuyong-hmex-intake`.
2. 使用 `wuyong-code-map` 建立现有材料的代码地图。
3. Design contracts with `wuyong-interface-designer`.
4. Plan work with `wuyong-vertical-slice-planner`.
5. Normalize tests with `wuyong-testcase-normalizer`.
6. Track evidence with `wuyong-evidence-guardian`.
7. Route reusable conclusions with `wuyong-knowledge-router`.
8. Audit any new or changed skill with `wuyong-skill-auditor`.
9. For persisted workflow/publish paths, run `wuyong-closeout-sync`; Direct Execution closes with Verification and a concise result.

For local creation, bugfix, healthcheck, documentation and long tasks, users start from `wuyong-task-wizard`. Instruction Analysis selects Direct or Managed execution without a numbered menu or routine safety confirmation.
For resuming an existing numbered task, users still start from the same public entry: `使用 $wuyong-task-wizard 123456`.

## v0.3 Hardening

- 8 个支撑 skill 已从骨架进入可安装 / 可自检状态。
- `scripts/audit_skill_cluster.py` 是本地集群审计入口。
- 根 install 脚本应能安装所有登记 skill。
- 每个登记 skill 应有 `README.md`、安装脚本、自检脚本和版本索引一致性。

## v0.4 Dry-Run

v0.4 的目标是证明 8 个支撑 skill 可以组成一条 deterministic dry-run 链路。
它不访问真实项目、不修改 `CONTEXT_ROOT`、不写 raw evidence。

入口：

```bash
python3 scripts/run_cluster_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest
```

dry-run 链路：

```text
hmex-intake
-> code-map
-> testcase-normalizer
-> interface-designer
-> vertical-slice-planner
-> evidence-guardian
-> knowledge-router
-> skill-auditor
```

## v0.5 Prompt Pack & Runbook

v0.5 的目标是把 skill cluster 转成可渲染、可审计的 Codex 启动 prompt。

入口：

- `prompt-packs/`
- `scripts/render_prompt_pack.py`
- `scripts/run_prompt_pack_selftest.py`

审计命令：

```bash
python3 scripts/render_prompt_pack.py --list
python3 scripts/run_prompt_pack_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest
```

## v0.6 Profile & Path Contract

v0.6 的目标是把 prompt pack 与 local dry-run profile 连接起来。
profile 只保存 synthetic examples。
真实 profile 应放在仓库外部，不提交到 `aiskill`。

入口：

- `profiles/`
- `scripts/validate_profile.py`
- `scripts/run_profile_selftest.py`
- `scripts/render_prompt_pack.py --profile`

审计命令：

```bash
python3 scripts/validate_profile.py profiles/examples/local-dry-run.example.json
python3 scripts/run_profile_selftest.py
python3 scripts/audit_skill_cluster.py --include-flow-selftest --include-prompt-pack-selftest --include-profile-selftest
```

## v0.7 CI & One-Command Healthcheck

v0.7 的目标是把所有 deterministic 检查收敛为 `scripts/run_all_checks.py`，并通过 GitHub Actions 在 push / pull_request / workflow_dispatch 时自动验证。

入口：

- `scripts/run_all_checks.py`
- `.github/workflows/ci.yml`
- `scripts/audit_skill_cluster.py --include-all-checks`

CI 只运行本地 deterministic 检查，不使用 secrets，不提交，不推送，不访问真实项目或 `CONTEXT_ROOT`。

## v0.8 Execution Skill Expansion

v0.8 的目标是补齐执行期能力：

- TDD slice
- Diagnose loop
- Operation guardrails
- Knowledge distillation

These skills connect planning to implementation without changing the v0.4 synthetic flow default chain. Real Worker execution can use TDD slice for implementation, diagnose loop for failures, operation guardrails for risky commands, and knowledge distiller after final summary.

## v0.9 Synthetic Execution Flow Selftest

v0.9 的目标是证明 execution skills 能组成 deterministic 执行期文档链路：

```text
operation-guardrails
-> tdd-slice
-> diagnose-loop
-> evidence-guardian
-> knowledge-distiller
-> skill-auditor
```

入口：

```bash
python3 scripts/run_execution_flow_selftest.py
python3 scripts/audit_skill_cluster.py --include-execution-flow-selftest
python3 scripts/run_all_checks.py
```

## v1.0 Release Candidate

`v1.0-rc1` is the release candidate boundary for the current cluster.

It freezes:

- 16 repo-managed `wuyong-*` skills.
- 19 prompt packs.
- Local dry-run profile example.
- Cluster-flow and execution-flow deterministic selftests.
- `scripts/run_all_checks.py` as the one-command healthcheck used by CI.

Release notes:

- `RELEASE_NOTES_V8.5.md`
- `RELEASE_NOTES_V8.4.md`
- `RELEASE_NOTES_V8.3.md`
- `RELEASE_NOTES_V8.2.md`
- `RELEASE_NOTES_V7.5.md`
- `RELEASE_NOTES_V7.4.md`
- `RELEASE_NOTES_V7.3.md`
- `RELEASE_NOTES_v1.0-rc1.md`

Release validation:

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/audit_skill_cluster.py --include-all-checks
python3 scripts/run_all_checks.py --include-install
```

## v1.1 Interactive Task Wizard

v1.1 的目标是把 Wuyong Skill Cluster 从“工具集合”变成“沟通式任务入口”。

入口：

- `wuyong-task-wizard`
- `prompt-packs/task-wizard.md`
- `scripts/run_task_wizard_selftest.py`

Task wizard 负责任务澄清、路径和资料收集、分级、内部路由和当前对话内继续执行。信息不足时最多先问 5 个编号选项或关键问题；判断为 large/playdown 时先进入 plan-only。

## v1.2 Conversation-First Task Wizard

用户打开 Codex 后可直接输入：

```text
使用 $wuyong-task-wizard
```

wizard 会以对话式方式收集背景、路径、资料、边界和验收，而不是要求用户先理解 prompt packs。

第一轮必须整理当前已知、当前缺失，并最多提出 5 个关键问题；信息足够后才输出 `Task Wizard Output`，真实执行前仍需用户确认。

## v1.3 Bug Fix Discipline

v1.3 新增 bug 修复纪律入口、prompt pack 和 deterministic selftest。

当前集群登记：

- repo-managed `wuyong-*` skills 以 `wuyong-skill-versions.md` 为准。
- 29 prompt packs.

## v1.4 Unified Interactive Task Wizard

v1.4 将 `wuyong-task-wizard` 固定为唯一公开入口。历史 v1.4 曾使用 6 项中文编号入口列表；当前公开行为已收口为 no-menu Instruction Analysis：用户直接描述任务，wizard 内部选择 healthcheck、bugfix、code-analysis、small-task、large-playdown、takeover 或 explicit optional gate。

用户不需要记忆内部 skill 名称；wizard 内部路由到 healthcheck、bugfix discipline、diagnose loop、tdd slice、operation guardrails、task playdown、evidence guardian 和 knowledge distiller。

## v1.5 Orphan Codex Takeover

v1.5 把“承接已有 Codex / 无上下文任务”加入统一公开入口。

默认流程：

1. 冻结现场，不改代码、不删除、不 reset、不 clean、不 commit、不 push、不跑长任务。
2. 只读重建 git 状态、最近提交、未提交改动、未跟踪文件、artifact、日志、测试输出和项目规则。
3. 只输出有证据支撑的候选任务目标，不把推断写成确定结论。
4. 生成 Takeover Report。
5. 用中文编号选项让用户选择只生成报告、创建上下文、plan-only、继续执行或停止。

## v1.6 Default Closeout Sync

v1.6 新增内部默认收尾同步能力：

- `wuyong-closeout-sync`
- `prompt-packs/closeout-sync.md`
- `scripts/run_closeout_sync_selftest.py`

`wuyong-task-wizard` 仍然是唯一公开入口。当前不显示固定公开入口列表；所有分支最终输出前默认进入 closeout checkpoint，检查 README / AGENTS.md / docs、CONTEXT_ROOT、ARTIFACT_ROOT 和 KNOWLEDGE_ROOT proposal，默认只生成报告或 proposal。真实写入前必须明确确认。

## v1.8 Code Analysis Menu And Frontend Business Map

v1.8 曾在历史入口模型中新增代码分析入口；当前行为是 no-menu Instruction Analysis，代码分析请求进入 `code-analysis` 内部 route。

分析代码二级菜单：

1. 分析前端代码
2. 分析后端代码
3. 分析接口 / 数据流
4. 分析测试覆盖
5. 只做代码地图

新增内部 canonical module：

- `wuyong-frontend-business-map`
- `prompt-packs/frontend-business-map.md`
- `scripts/run_frontend_business_map_selftest.py`

`分析前端代码` 以 `wuyong-code-map` 为统一图谱底座，并内部路由到 `wuyong-frontend-business-map` 作为前端 adapter，用于输出 code-map 可消费的页面/控件/交互候选、Control Semantics Table、Manual / Testcase Mapping 和 Click Path Model。根级 `wuyong-business-map` 需要前端页面/控件业务语义时也可以调度该内部模块；用户不需要记住内部模块名称。

## V5.0 Agent-Friendly Project Starter

`wuyong-task-wizard` 保留 agent-friendly project starter 能力，但它不再是默认公开分支。只有用户明确请求创建 agent-friendly 新项目、scaffold project 或初始化项目骨架时，才进入 explicit optional gate。

二级 route metadata 为：

- `new-project.agent-friendly-plan`
- `new-project.agent-friendly-scaffold`

plan 默认只输出新项目目标、目录结构、first vertical slice、allowed/no-touch、validation commands 和 project start report，不写文件。scaffold 只有在 target directory、allowed_files / allowed_writes、no_touch、file list、max_change_budget 和 validation command 都确认后才执行；不覆盖已有文件，不初始化 git，不 commit，不 push，不创建 PR。模板在 `templates/agent-friendly-project/`，脚本为 `scripts/scaffold_agent_friendly_project.py`，prompt pack 为 `prompt-packs/agent-friendly-project.md`。

## v1.8 Observational Context Compression

v1.8 同时增加 TACO-inspired 的 observation compression 能力，release/V6.0 补充 RTK-inspired 但 aiskill-native 的 Observation Intake Layer：

- `scripts/context_observation_compressor.py`
- `scripts/context_observation_intake.py`
- `scripts/context_observation_gain.py`
- `scripts/observation_rewrite_plan.py`
- `scripts/wuyong_observe.py`
- `scripts/run_context_observation_compressor_selftest.py`
- `scripts/run_observation_parser_taxonomy_selftest.py`
- `scripts/run_context_observation_intake_selftest.py`
- `scripts/run_context_observation_gain_selftest.py`
- `scripts/run_observation_rewrite_plan_selftest.py`
- `scripts/run_wuyong_observe_selftest.py`
- `templates/context-compression-rule/`
- `external-projects/`

它用于压缩 terminal / worker / test / browser artifact listing 噪音。raw stdout/stderr 先进入 `ARTIFACT_ROOT/raw-output/`，再生成 compressed observation、metadata、summary 和 runtime-output ledger 到 `CONTEXT_ROOT`。raw output 不进入 Markdown-only context；CONTEXT_ROOT 只保存 compressed observation、ledger、summary、manifest 和 artifact links。compressed observation 缺少 `artifact_link` 时必须 blocked；gain 统计只读本地 event metadata，不联网、不 telemetry；rewrite planner 只能 suggest，不能自动执行；`wuyong_observe.py` wrapper 只能显式调用，且必须受 Policy Decision / Resume Gate 约束。aiskill 不吸收 RTK hook install、telemetry、auto rewrite default 或 Rust CLI 产品形态。大输出没有命中保守规则时生成 `uncovered_big_output` signal 并阻止 raw body 进入 context。若压缩隐藏了关键信息，wizard / worker / closeout 必须输出 `compression_feedback: need_full_output` 并读取 raw artifact；错误保真优先于 token saving。

## v1.8.1 Task Wizard Habit Re-Entry

该历史阶段修复了 closeout 后继续执行容易退化成单会话的问题。当前合同进一步规定：每个 task/slice/resume 重新检查 gate；Ultra target 固定为 8、effective 为 0..8，低于 8 必须有 Downshift。agent evidence 仍不能替代验证证据。

## V7.3 Adaptive Concurrency Contract

V7.3 明确 adaptive concurrency 只是一组 contract / gate / metadata planner 规则和 bounded wave plan。它不恢复旧 Supervisor / broker，不提供 worker cohort 启动面，也不是实际 runtime scheduler。真实 spawned sub-agent / Codex worker 生命周期仍由当前 runtime 或外层系统负责。

Ready work 必须是 materialized ready work unit，而不是角色清单、抽象并发愿望或未拆解计划。每个 unit 至少要有 `work_unit_id`、scope、allowed/no-touch 路径边界、依赖、风险和 verification hint。planner 输出必须把 work units 分成 conflict-free `serialization_waves`，并显式区分：

- `runnable_now`：当前 wave 内可立即运行且互不冲突的 units。
- `deferred_work_units`：因依赖、路径冲突、资源冲突、风险或 task ceiling 推迟的 units。
- `runnable_width`：当前可并发宽度。
- `desired_target_agent_count`：期望目标。
- `effective_target_agent_count`：受 materialized work units、runtime capacity、risk、conflict 和 `task_agent_ceiling` 限制后的有限 cohort 目标；当前可立即分配的 batch 由 `runnable_now`、`runnable_width` 和 `spawn_batch_size` 约束。
- `no_static_agent_ceiling`：只说明没有 mode 静态硬上限，不代表无限 spawn；legacy metadata 缺失时必须显示 unknown。

codexmgr 是 V7.3 adaptive concurrency metadata 的 canonical local UI / SQLite authority。它展示 planner fields、summary 和 artifact links，但不添加 spawn / kill / shell / git / tmux / browser / write / test / commit / push 控制入口。独立发布说明见 `RELEASE_NOTES_V7.3.md`。

## V7.4 Adaptive Concurrency Metadata Enforcement

V7.4 是 V7.3 adaptive concurrency contract 的发布身份和 enforcement 补强。它把 habit-lite / full / ultra 的文档、config 和 capability scheduling metadata 对齐到同一套 dependency-aware wave planner 语义，但仍不是实际 runtime scheduler。

## Explicit Delegation Intent and Downshift Transparency

用户显式调用 `wuyong-habit-full`、`wuyong-habit-ultra` 或 `wuyong-workflow-runtime` 时，必须视为 delegation / workflow planning signal，而不只是纪律标签或文档标签。

- wizard 必须先尝试 materialize work units。
- 可并行任务不得 silent no_spawn。
- no_spawn 必须带 Delegation Downshift Record，至少说明 host capability、materialized work units、effective target agent count 和 downshift reasons。
- workflow route 没有执行真实 delegation 时，必须说明 host capability、policy、conflict 或 insufficient boundary。
- role-only checklist 不能算 subagent evidence。
- worker evidence 需要 `runtime_agent_id` 或 `spawn_call_id`。
- 该规则不新增 public route，不恢复旧 Supervisor / broker / bridge / worktree scheduler，不默认启用 external-agent-driver，也不允许 worker commit / push。

V7.4 固定以下迁移语义：

- habit lite/full/ultra 的 declared baseline 为 2/4/8；Ultra declared/concurrent/refill target 固定为 8，effective 为 0..8。
- adaptive planning 仍受 work units、capacity、risk、conflict 与 verification 约束；Ultra mode ceiling 为 8。
- 每轮计划必须输出有限 `desired_target_agent_count` / `effective_target_agent_count`；任何低于 Ultra target 的结果必须解释。
- `execution_plan_status` 必须区分 `allowed`、`blocked` 和 `planning_required`；legacy metadata 缺失时展示层必须显示 `unknown`、`-` 或 explicit gap。
- ready work 必须 materialize 成 work unit，至少包含 `work_unit_id`、scope、allowed/no-touch 路径、依赖、风险、resource class、verification hint 和 state。
- planner 必须输出 dependency-aware `serialization_waves`、`runnable_now`、`deferred_work_units`、`runnable_width` 和 `spawn_batch_size`。

这些字段只用于 plan、gate、展示和 review。它们不能替代真实 spawn evidence、Slice Contract、Policy Decision、Verification Gate、Change Impact Review 或验证命令。V7.4 不新增 task-wizard public route，不恢复旧 Supervisor / broker / bridge / worktree 控制面。独立发布说明见 `RELEASE_NOTES_V7.4.md`。

## V4.3 Capability Metadata & Routing Observability

V4.3 增加机器可读 capability metadata 和 routing observability，同时保持：

- `wuyong-task-wizard` 是唯一公开入口。
- 当前公开行为为 no-menu Instruction Analysis；不得恢复固定公开入口列表或新增默认公开入口，除非用户明确授权扩展公开入口。
- `wuyong-skill-versions.md` 仍然是版本和 path 的 source of truth。
- `registry/wuyong-skill-capabilities.json` 是派生索引，只由脚本生成和检查。

新增检查覆盖 capability metadata coverage、capability registry freshness、trigger eval coverage、routing consistency、risk field coverage、public entry uniqueness 和 docs / registry skill-count drift。

## v1.7 Root Layout Detection

v1.7 新增 root storage layout 检测：

- CONTEXT_ROOT 兼容已有规范，默认 Markdown-only，推荐 `project_slug/tasks/task_id/runs/run_id`。
- ARTIFACT_ROOT 存 raw evidence，推荐 `project_slug/task_id/run_id/artifact-manifest.json`。
- KNOWLEDGE_ROOT 有 README / AGENTS 时遵守已有知识库规范，不强制迁移。
- 空目录或无规范目录只在用户编号确认后初始化。

## Shared Outputs

- Work orders: `templates/work-order/template.md`
- Evidence manifests: `templates/evidence-manifest/template.md`
- Knowledge update proposals: `templates/knowledge-update-proposal/template.md`
- Playbooks: `playbooks/`
- Upstream audits: `upstream-audits/`

## v1.9 Correction Memory

v1.9 新增内部 correction memory 能力：

- `wuyong-correction-memory`
- `prompt-packs/correction-memory.md`

它只作为 `wuyong-task-wizard` 内部能力工作：preflight recall、live correction capture、Avoidance Checklist 和 closeout promotion proposal。公开入口仍然只有 `$wuyong-task-wizard`，不新增公开入口。该能力参考 self-improvement / extract-learnings 类 skill 的成熟模式，但不复制第三方源码、不强制 `.learnings/`、不安装 hooks、不自动写全局 memory。

v1.9.1 将 correction memory 扩展为轻量 self-improving 闭环：默认使用 `TASK_CONTEXT_ROOT/self-improving/`，维护 `memory.md` HOT 记忆、`projects/` / `domains/` WARM 记忆和 `archive/` COLD 记忆，同时记录 corrections、errors、feature requests 和 reflections。`wuyong-task-wizard` 启动/恢复/同任务命令 preflight 输出 Self-Improving Preflight；`wuyong-habit-full` closeout 输出 postflight learning summary。命令错误和反思写入前必须脱敏，HOT 默认保持短小，COLD 默认不加载。

v1.9.2 / `wuyong-correction-memory` 0.3 增加 Skill Defect Assessment：correction memory 不只记住问题，还要判断问题是否来自 skill 本身规则缺口。如果是，输出 Aiskill Update Suggestion，列出 related_skill、建议修改文件、selftest gap、验证命令和用户确认要求，方便用户回到 `aiskill` 更新对应特性。

## v2.7 Forward Sync Gate

当 Codex 在旧 release 分支修复 `wuyong-*` skill，例如 `release/V2.2`，`wuyong-task-wizard` closeout 必须先运行 Forward Sync Gate。`scripts/wuyong_forward_sync.py plan --base V2.2` 会列出所有更高 `release/V*` 目标分支；在用户明确同意前，高版本分支只能处于 planned / blocked-pending-user-confirmation 状态。真实同步必须使用 `scripts/wuyong_forward_sync.py apply --base V2.2 --commit <sha> --confirmed`，并逐分支记录 applied / conflict / blocked / verified。未确认时不得 checkout、cherry-pick、worktree 写入、commit 或 push 高版本分支。

v1.9 同时强化 task wizard 的运行时可见性要求：wizard 启动时必须按需读取 `wuyong-task-wizard/internal-modules/wuyong-habit/MODULE.md` 和 `wuyong-task-wizard/internal-modules/wuyong-correction-memory/MODULE.md`，输出 Correction Memory Status，并遵守 habit 的首条进度、约 30 秒持续进度、总耗时和北京时间。显式旧入口仍读取对应 compatibility skill。健康检查新增当前 `CODEX_HOME` 安装一致性检查：`scripts/wuyong_skill_versions.py verify --check-installed` 会比较已安装 skill 的 VERSION 和文件内容哈希，`scripts/run_all_checks.py --include-current-install` 会把该检查纳入一键验证。

## v2.0 Active Route Skills

v2.0 强化一级路由的运行期 skill 使用契约。slice-first 迁移后，`routing-matrix.md` 的一级路由表达 route slice template；当前一级路由为 6 个。closeout 后继续同一 wizard 对话时，必须重新检查 Slice Contract、Execution Gate、Verification Gate 和必要的 correction recall；不能把第一次任务的 Habit Mode Status 或 route skill 状态直接复用为后续执行证据。

## v2.1 Task Context Resume

v2.1 新增内部 `wuyong-task-context`，负责 6 位任务编号、task-record、run-record、resume-card、task-kb、lease 和 closeout footer。公开入口仍然只有 `$wuyong-task-wizard`；`$wuyong-task-wizard 123456` 是 activation argument，进入 resume protocol，不新增公开入口。

## v2.3 Healthcheck Modes

健康检查请求由 `$wuyong-task-wizard` 的 `healthcheck` 内部 route template 承接，不新增公开入口，也不要求用户选择内部 skill 名称。该 route 的公共能力固定为 `wuyong-task-context`、`wuyong-context-budgeter`、`wuyong-habit` 和 `wuyong-correction-memory`。

健康检查二级路由：

- `healthcheck.quick`
- `healthcheck.current-install`
- `healthcheck.full`
- `healthcheck.full-install`

`wuyong-skill-auditor` 在二级路由确定并真实运行 audit / checks 前只能是 `conditional-pending`；`scripts/*` 命令必须记录为 command evidence。`scripts/run_all_checks.py` 支持 `--mode quick|current-install|full|full-install`，JSON 输出带 metadata、summary 和 checks，用于 wizard 的 Healthcheck Result Matrix。
