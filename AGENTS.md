# AGENTS.md

## Repository role

This repository is an AI-readable and AI-maintained personal Codex skill source repository. It maintains Wu Yong's repo-managed `wuyong-*` skill source and the local control plane around those skills.

`README.md` remains the entry and navigation document. This file is the short project-level execution rule file for Codex and general agents.

## First file to read

Always read `README.md` first when asked to use this repository, install skills from this repository, or understand Wu Yong's skills.

After README, read this file for execution constraints. Read `CLAUDE.md` only when operating through Claude Code or when Claude-specific workflow guidance is needed.

## Public entry

The only public task entry is `wuyong-task-wizard`.

## Output language policy

All user-visible outputs must use Simplified Chinese by default. This includes narration, menus, numbered choices, status sections, progress updates, reports, closeout summaries, review findings, and final answers. Only proper nouns and text that must remain exact for fidelity may stay in the original form, such as code identifiers, file paths, commands, API names, field names, quoted user input, and raw evidence excerpts. Do not switch generated prose to English unless the user explicitly requests an English output for that turn.

`wuyong-task-wizard` does not display a fixed public menu. The user describes the task directly; the wizard performs Instruction Analysis, then selects an internal route template. Agent-friendly scaffold and commit / push / PR / publish are explicit optional routes / gates that require a direct user request and their own authorization checks. Do not turn `wuyong-task-context`, `wuyong-closeout-sync`, `wuyong-correction-memory`, `wuyong-policy-enforcer`, or other internal support skills into user-facing required choices. Users should not need to remember internal skill names.

Internal skills are lazy-loaded by route and phase. Do not load every skill at startup.

Native Codex is the default method executor. Superpowers is disabled and not required unless the user explicitly requests Superpowers, calls a concrete `superpowers:*` skill, sets `superpowers_enabled=true`, or uses a compatible explicit modifier. Default routes must not inspect the Superpowers host catalog/trust state, generate a Superpowers MethodInvocation, or add `superpowers` to `required_route_skills`. An unavailable explicitly selected provider falls back to native Codex unless the user explicitly requires it as a hard precondition.

Ordinary readonly analysis, healthcheck, single bugfix, small feature, single-module/document/test changes and clear medium work use Direct Execution: inspect, change, verify, report. They do not require Workflow Admission, task numbers, `codex_context`, `codex_artifact`, closeout reports or final artifact copies. Managed Workflow is reserved for explicit workflow/loop modifiers, multi-stage long work, persistence/resume/takeover, bounded recovery or genuinely coordinated work units.

Engineering verbs such as 修改、修复、实现、开发、重构、优化、更新、删除冗余代码、补充测试、改造 authorize related reads, writes and local validation inside the current target repository. Do not ask again for routine design, file edits, tests or phase continuation. Ask only for missing information that materially changes correctness or crosses a high-risk boundary.

Multi-process Supervisor / broker / bridge / worktree control-plane skills have been removed from this repository. `-s` / `--supervisor` may remain parse-compatible, but it must report `blocked-control-plane-removed`, must not output broker console commands, must not launch or attach workers, and must fall back to ordinary slice-first task-wizard routes when multi-process collaboration is not available.

No `-s` / `--supervisor` means non-supervisor mode: `supervisor_requested=false`, `worker_mode_required=false`, `worker_cohort_required=false`, `supervisor_worker_mode=not-required`, and `supervisor_worker_gate_status=not-required`. Do not infer or auto-upgrade to Supervisor mode from task size, 第 5 项 route, playdown, previous context, or internal decomposition; task size only chooses the ordinary wizard route, habit mode, playdown plan/full execution, or a recommendation to restart with `-s` / `--supervisor`.

Wizard lifecycle is latched for the current Codex process after `$wuyong-task-wizard` activation until the user explicitly exits wizard mode. Direct Execution may remain single-agent and artifact-free. Managed Workflow or an explicit habit modifier resolves canonical `wuyong-habit` with a lite / full / ultra profile only when runnable work units exist; then clean up visible habit-managed runtime subagents from the prior segment and ask `wuyong-runtime-foundation.spawn-driver` for real delegation. lite / full / ultra use baseline preferences 2 / 4 / 8, not unconditional hard floors; actual effective count is bounded by materialized work units, runtime capacity, risk, conflict, task ceiling and verification capacity. Refill is event-driven: any managed agent producing a slot-release event (`completed`, `failed`, `closed`, `cancelled`, or `cleaned`) releases one slot and must immediately trigger a ready-queue rescan without waiting for the rest of its batch or wave. `stale` is not a slot-release event; cleanup or reattach must succeed before that slot can be reused. While ready independent work remains and no allowed downshift reason exists, keep the active pool at the effective target; prefer `followup_task` to reuse the completed idle agent thread, then fall back to `spawn_agent` when reuse is unavailable. Every dispatch must bind a unique host-verified `assignment_id` and a real `runtime_agent_id` or `spawn_call_id`: assignment identifies one delegation, while runtime identity proves the real agent thread. One runtime thread may be reused serially, but it must never hold two inflight assignments, and active / inflight work units must remain in conflict checks until their slot-release event is recorded. If the host cannot provide real subagent delegation, report `spawn_driver_status=host_capability_required` and mark activation partial / blocked; do not represent same-session role play or checklist output as real agent evidence. When the host exposes model routing, prefer `gpt-5.6` for complex coordination and verification and allow `gpt-5.6-terra` for lightweight read-only scans; routing availability or latency must not delay an otherwise runnable refill. Long-running wizard / habit work must print progress about every 30 seconds.


On Windows, use `py -3 scripts/codex_tui_keymap_guard.py --format json` to check whether the current Codex profile disables the `Ctrl+T` transcript overlay. Repository Windows installation (`.\install.ps1` / `.\platform\windows\install.ps1`) runs this check in check-only mode by default and does not write `config.toml`; use `--fix-codex-tui-keymap` only when the user explicitly wants the installer to write the keymap fix, or `--skip-codex-tui-keymap-check` to skip the guard. Outside the install route, writing the user `config.toml` still requires explicit `--fix`.

V5.8 removed the former Supervisor browser UI, public HTTP server, browser-facing endpoints, and browser-launch shortcut surface from task-wizard. The user has explicitly authorized one narrow replacement: `wuyong-task-wizard` may auto-open a local Wizard management page for Task Queue Gate input. This page may use a localhost-only, token-gated task queue API that writes only the resolved `task-queue.json`; it must not expose Supervisor Web UI, LAN/public HTTP, arbitrary file writes, browser automation for execution, tmux / terminal / browser control, worker launch, commit, push, or PR actions. Supervisor evidence and session inspection still stays in CLI, session files, final reports, evidence index, and broker console commands. Manual worker result validate/stage/ingest/repair remains a CLI capability and must not be routed through any browser facade.

### V8.0 Runtime Foundation Policy

`wuyong-runtime-foundation` is the new shared infrastructure layer for runtime core, spawn driver, worktree adapter, agent result cache and runner primitives. It is not a restoration of the old Supervisor / broker / bridge / worktree scheduler.

Foundation components may be used only through Slice Contract, Policy Decision, Path Boundary, Runtime Observation Contract, Verification Gate and the relevant publish / ownership gates. `worktree-adapter` is a feature-gated Git isolation adapter. `spawn-driver` is a feature-gated agent delegation adapter. `agent-result-cache` stores evidence inputs, not completion claims. `runner-primitives` are fixed deterministic primitives; do not run AI-generated arbitrary scripts by default.

`runtime-core` writes raw artifacts only to `ARTIFACT_ROOT`. The project-local runtime foundation code root is `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation`; raw runtime artifacts are under `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime`. Worker agents do not commit or push, and force push remains forbidden.

## Local source boundary

The local source boundary is the root-level `wuyong-*` skill directories registered in the fenced JSON registry inside `wuyong-skill-versions.md`.

Do not look for, restore, generate, or maintain non-`wuyong-*` local skill source in this repository.

When deciding versions or repo-managed skill paths, read `wuyong-skill-versions.md` first, then read each skill's `VERSION` file if needed. `registry/wuyong-skill-capabilities.json` is derived capability metadata, not the version source of truth.

## Do not vendor third-party skills

Third-party skills are not vendored here. Record third-party skill information only in `EXTERNAL_SKILLS.md`, `upstream-audits/`, or `external-projects/`.

Do not copy third-party source, generated wrappers, or external skill installers into this repository unless the user explicitly authorizes a local maintenance change.

## Required files and registries

Every repo-managed `wuyong-*` skill must have:

- `SKILL.md`
- `VERSION`
- `skill.capability.json`
- an entry in the fenced JSON registry in `wuyong-skill-versions.md`

Capability registry rules:

- Per-skill metadata lives in each `skill.capability.json`.
- `registry/wuyong-skill-capabilities.json` is generated and checked by scripts.
- Do not edit generated capability registry content as the source of truth.
- `wuyong-optimize-test` is a repo-managed Test Co-change Gate / execution-support skill. It may be explicitly called or lazy-loaded by task-wizard, but it must not become a public wizard menu item.

## Common commands

Use the root healthcheck first for repository-level validation:

```bash
python3 scripts/validate_skills.py
python3 scripts/docs_list.py
python3 scripts/run_all_checks.py --mode quick
python3 scripts/run_validate_skills_selftest.py
python3 scripts/run_docs_list_selftest.py
python3 scripts/run_safe_commit_selftest.py
python3 scripts/run_codereview_selftest.py
python3 scripts/run_sync_codex_prompts_selftest.py
python3 scripts/run_communication_artifact_gate_selftest.py
python3 scripts/run_human_ownership_gate_selftest.py
python3 scripts/run_security_review_trigger_selftest.py
python3 scripts/run_test_oracle_contract_selftest.py
python3 scripts/run_runtime_observation_contract_selftest.py
python3 scripts/run_aiskill_effectiveness_metrics_selftest.py
python3 scripts/run_all_checks.py --mode full --format json --summary-only
python3 scripts/run_all_checks.py --include-install
python3 scripts/run_all_checks.py --include-current-install
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/wuyong_skill_versions.py verify --check-installed
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
```

On a Windows host where SafeNet-style protected bytes make
`scripts/run_tracked_python.py` repeatedly inspect repo-local `.pyc` files,
use `py -3 scripts/run_all_checks_protected.py <same arguments>`. This is a
thin environment launcher for the canonical `run_all_checks.py`; it disables
implicit bytecode writes and uses a random external owner directory plus a
nested pycache. POSIX owner/mode and both post-creation identities are checked;
prefix tampering after claim fails closed. Normal and child-failure exits remove
the complete claimed directory; recovery only removes the fixed path or a
directly relocated same-identity child of the fixed temp root. Deeper/escaped
relocations are ownership-ambiguous and preserved instead of recursively scanned.
Setup runs no child/plugin code;
an active same-identity actor racing the initial `mkdir`/identity read is outside
this compatibility launcher's threat model and must not be described as covered.
Because protected Windows Git tests can legitimately exceed the
canonical 300-second outer watchdog, the launcher supplies the existing
`--check-timeout-seconds 600` option unless the caller already set a CLI or
environment override (including an unambiguous argparse abbreviation). It does
not change internal test timeouts, the check plan, or completion rules. Normal UTF-8 workspaces may continue to use
`run_all_checks.py` directly.

## Validation policy

Run validation that matches the change scope. For documentation-only changes to root agent rules and README navigation, `python3 scripts/run_all_checks.py --mode quick` is normally sufficient.

If you change capability metadata, generated registry files, prompt packs, skill files, version registration, or validation scripts, run the relevant checks listed above. For broad skill or registry changes, prefer `python3 scripts/run_all_checks.py --mode full --format json --summary-only`; write full JSON to an artifact/log file when detailed tails are needed.

Do not write `partial`, `blocked`, or `unverified` as `pass`. Completion claims require actual command evidence or an explicit `unverified` statement.

## Editing rules

Keep edits scoped to the requested files and the repository's existing structure. Do not move README's entry role into AGENTS or CLAUDE. Keep release history and architecture narrative in README and `WUYONG_SKILL_CLUSTER.md`.

When adding or modifying a skill, follow `CUSTOM_SKILL_SPEC.md`. New repo-managed skills must be named `wuyong-*`, live at the repository root, and update `wuyong-skill-versions.md`.

Do not write secrets, tokens, cookies, passwords, private keys, or private session material into repository files.

## Path and evidence policy

Raw evidence, raw logs, traces, terminal transcripts, screenshots, videos, JSON dumps, and binary artifacts must not be written into Markdown-only context.

`TASK_CONTEXT_ROOT` remains a global lightweight task index for task numbers, resume, leases, registry, snapshots, and links. Do not make it project-level.

For persisted Managed Workflow, resume/takeover, bounded loop or explicit context-saving tasks, `CONTEXT_ROOT` must be `<IMPLEMENTATION_ROOT>/codex_context` and `ARTIFACT_ROOT` must be `<IMPLEMENTATION_ROOT>/codex_artifact`. Direct Execution does not create them. Existing global `context_root` / `artifact_root`, environment values, and explicit external roots are ignored diagnostics for persisted wizard state.

When task-wizard initializes project runtime roots, use `python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <IMPLEMENTATION_ROOT> --project-slug <project_slug> --format json` or the task/run form with `--task-id <task_id> --run-id <run_id>`. This is an internal Root Layout Decision Option action, not an additional task-wizard menu item. It must be non-destructive, must not overwrite existing `README.md` / `AGENTS.md`, must not allocate a task number, must not write raw evidence, and must not create `codex_knowledge`.

`CONTEXT_ROOT` contains Markdown summaries, handoffs, manifests, compressed observations, and artifact links only.

`ARTIFACT_ROOT` contains raw evidence and artifact manifests.

`KNOWLEDGE_ROOT` remains a global long-term knowledge root and is proposal-first by default. Do not create project `codex_knowledge` by default, and do not promote a knowledge proposal into verified knowledge without the relevant governance and user confirmation.

RTK-inspired observation capabilities are internal support under Runtime Output Sync Gate, Evidence Guardian, and Task Context; they do not create a new public entry and do not add an additional task-wizard menu item. Raw command / worker / test evidence must go to `ARTIFACT_ROOT`; compressed observations, ledgers, summaries, manifests, and links may go to `CONTEXT_ROOT`. Gain reports may only read local event metadata and must not perform network calls or telemetry. Rewrite planning is suggest-only. `scripts/wuyong_observe.py` is an explicit wrapper only and may run only after the relevant Policy Decision / Resume Gate. Do not absorb RTK hook install, telemetry, default automatic rewrite, or Rust CLI product shape. Preserve errors, traceback, exit code, and full-output recovery before optimizing token savings.

Using task-wizard alone does not authorize or require runtime persistence. Only a persisted route creates or updates current-project `codex_context` / `codex_artifact`; if such a route cannot determine or write the implementation root, that persisted route is blocked. Direct Execution may continue without these roots. Knowledge remains proposal-first and verified promotion still requires governance and user confirmation.

## Git policy

Default behavior is no commit and no push.

Do not create a new branch unless the user gives a direct branch-creation command. If the user asks to work on a specific release branch, stay on that release branch; do not create a protective or scoped branch by default.

Do not run force push.

Commit and push are allowed after explicit user confirmation. A direct user instruction such as `提交`、`commit`、`push`、`提交并push` counts as confirmation for the named action(s); do not ask for an extra numbered confirmation only to repeat the same intent. Treat commit and push as separate authorization scopes only when the user did not explicitly request both, when the package scope is ambiguous, or when the action would affect paths outside the allowed package. Force push remains prohibited.

Inside wizard mode, any commit / push / publish request must first pass Publish Package Gate: Closeout Sync Report, Runtime Output Sync Gate, Change Impact Review, Verification Gate, and allowed-path package review. Commit packages exclude `codex_context/` and `codex_artifact/` by default; include context/artifact only when the user explicitly authorizes committing context/artifact and the files are reviewed and inside allowed paths. Raw `ARTIFACT_ROOT` evidence is not automatically committed.

`main` is an allowed commit and push target when the user explicitly authorizes committing and pushing `main`. Do not create a branch only to avoid working on `main`; branch creation still requires a direct branch-creation command. For release-specific work, stay on the user-specified release branch unless the user directly instructs you to create or switch to another branch.

When a fix or update is based on an older `release/V*` branch, obey the Forward Sync Gate before touching higher release branches:

```bash
python3 scripts/wuyong_forward_sync.py plan --base <Vx.y>
```

Without explicit user confirmation, do not checkout, cherry-pick, write worktrees, commit, or push higher-version release branches. Only after confirmation may the apply command be used:

```bash
python3 scripts/wuyong_forward_sync.py apply --base <Vx.y> --commit <sha> --confirmed
```

When commit is authorized, prefer `python3 scripts/safe_commit.py "message" file1 file2 ...`. It clears staged state and stages only explicit paths; never pass `.`.

## Skill creation policy

Use `CUSTOM_SKILL_SPEC.md` as the contract for all new `wuyong-*` skills.

Do not create non-`wuyong-*` skill directories. Do not vendor third-party skills. Do not change install logic unless the user explicitly asks for an install behavior change.

## Task wizard policy

`wuyong-task-wizard` is the only public entry. It uses no-menu Instruction Analysis: the user directly describes the task, and the wizard selects one internal route template such as healthcheck, bugfix, code-analysis, small-task, large-playdown, or takeover. These route templates are internal execution choices, not user-facing required menu items.

Agent-friendly scaffold and commit / push / PR / publish remain explicit optional routes / gates, not public menu branches.

When a writable bugfix, small-task, formal vertical-slice, test-complement slice, or publish package contains behavior-related code changes, task-wizard may route through `wuyong-optimize-test` as a Test Co-change Gate. Existing `test/` roots are reused, missing project-level `test/` roots may be created non-destructively inside the current `IMPLEMENTATION_ROOT`, and waived test scope must remain `waived_by_user` rather than verified.

Requests to continue a six-digit task number must enter task context resume / preflight before execution. Do not bypass resume checks by treating the request as a normal shell, browser, tmux, git, or file-edit command.

## Deterministic rule modules

For release/V5.7 and later, deterministic Python modules are the execution source for rules that can be code-enforced. Markdown remains explanation and fallback guidance.

- Activation parsing: `scripts/parse_task_wizard_activation.py`
- Route uniqueness: `scripts/wuyong_route_engine.py`
- Healthcheck command plan: `scripts/healthcheck_plan.py`
- Habit activation gate: `scripts/habit_gate.py`
- Habit sub-agent reattach gate: `scripts/habit_subagent_reattach_gate.py`
- Habit agent cleanup gate: `scripts/habit_agent_cleanup_gate.py`
- Habit full closeout output contract: `scripts/habit_closeout_contract.py`
- Token economy command-before-output gate: `scripts/token_economy_gate.py`
- Same-task and verification command guard: `scripts/command_guard_engine.py`
- Policy decision JSON: `scripts/policy_decision_engine.py`
- Path boundary exclusions: `scripts/path_boundary.py`
- Verification completion gate: `scripts/verification_gate.py`
- Communication artifact reviewability gate: `scripts/communication_artifact_gate.py`
- Human ownership publish gate: `scripts/human_ownership_gate.py`
- Security review trigger: `scripts/security_review_trigger.py`
- Test oracle contract: `scripts/test_oracle_contract.py`
- Runtime observation contract: `scripts/runtime_observation_contract.py`
- Aiskill effectiveness metrics helper: `scripts/aiskill_effectiveness_metrics.py`
- Concurrent task number allocation: `wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py`
- manual ingest safety: `wuyong-task-wizard/supervisor/safety.py`
- Supervisor gate model: `wuyong-task-wizard/supervisor/protocol.py`
- Session summary and ready tasks: `wuyong-task-wizard/supervisor/session_summary.py`

When changing these areas, add or update the matching selftest and keep it wired into `scripts/run_all_checks.py`. Do not reintroduce duplicate prompt-only parsers for task numbers, supervisor flags, healthcheck commands, safety scans, or session status.

## Control plane policy

Policy Decision may be implicit for ordinary repo-scoped engineering work: `allow / explicit-user-engineering-request / current-repository-only`. Only `needs_user_decision` and `block` are user-visible. Repository-external writes, credentials/system configuration, production, irreversible migration, large user-data deletion, paid services, ambiguous target repository/branch and unrequested publish actions remain high-risk boundaries; force push remains blocked.

Human-facing reports, handoffs, review requests, PR / publish summaries and closeout summaries must pass Communication Artifact Gate before being written into Markdown context or used as completion evidence. Oversized AI-generated longform should be compressed and linked, not pasted wholesale.

Commit / push / publish routes must pass Human Ownership Gate: the human owner must be able to explain what changed, why, how it was verified, the risks, and rollback or next steps. Unknown AI-generated code, unreviewed diff, or unreviewed tests cannot be claimed ready to publish.

Security-sensitive diffs touching auth, session, token, permission, sanitizer, parser, regex, crypto, webhook, OAuth, JWT, RBAC or admin areas must pass Security Review Trigger and any required security / negative-test review before completion claims.

Simple behavior changes use lightweight acceptance/regression/verification criteria. Complex protocol, migration, security or state-machine work uses the full Test Oracle Contract. A user waiver is allowed only as waived scope; it must not be reported as verified.

For behavior-related code diffs, Test Co-change Gate should map changed source files to updated tests, a manifest entry, or an explicit waiver. Bugfixes need regression cases, and security / auth / parser / migration changes should include negative cases where applicable. Without test evidence or waiver, final status cannot be fully verified or `done`.

Reviewer contexts should default to `fresh-minimal`: task spec, approved plan, diff summary, changed files, acceptance matrix, validation results, known risks and evidence links are included; full chat history, worker reasoning, raw logs unless needed and unreviewed AI longform are excluded.

Runtime Observation Contract permits controlled read-only observations such as logs, healthchecks, browser console, network trace, process status, port checks and redacted readonly DB probes. Mutating observations or write credentials remain blocked unless a separate Policy Decision and explicit user authorization allow that action; raw observations stay in `ARTIFACT_ROOT`.

Before any completed claim, there must be a Verification Gate with an acceptance matrix and completion decision. Direct Execution may perform it in memory without a closeout artifact.

If there is a diff, perform a Change Impact Review before final closeout. If there is no diff, mark it not applicable.

Runtime claims such as `used`, `satisfied`, `verified`, or `completed` require evidence. Do not represent role play or a checklist as real subagent evidence.

## Completion standard

Final output must name the changed files, summarize the actual change, list the validation commands that were run, and state their results.

If validation was not run, say `unverified` and explain why. If validation failed or was blocked, report that status directly.

## When unsure

Default to read-only inspection, then ask for the smallest missing decision. Prefer README, `WUYONG_SKILL_CLUSTER.md`, `CUSTOM_SKILL_SPEC.md`, `wuyong-skill-versions.md`, and the relevant `SKILL.md` over assumptions.
