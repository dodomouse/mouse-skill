# CLAUDE.md

## Read order

When Claude Code enters this repository, read `README.md` first. Do not skip it as a normal documentation file; it is the AI entry and navigation file for this repository.

Then read this `CLAUDE.md`. Read `AGENTS.md` when you need the full project-level execution rules or when a rule here points to shared Codex / agent policy.

## Working mode

Use short context and read on demand. Do not load every `wuyong-*` skill at startup.

Plan first, then execute. Before editing, confirm the task scope, allowed paths, no-touch paths, validation commands, and whether the task is read-only, documentation-only, implementation, or release work.

Multi-process Supervisor / broker / bridge / worktree control-plane skills have been removed from this repository. `-s` / `--supervisor` may remain parse-compatible, but it must report `blocked-control-plane-removed`, must not output broker console commands, must not launch or attach workers, and must fall back to ordinary slice-first task-wizard routes when multi-process collaboration is not available.

No `-s` / `--supervisor` means non-supervisor mode: `supervisor_requested=false`, `worker_mode_required=false`, `worker_cohort_required=false`, `supervisor_worker_mode=not-required`, and `supervisor_worker_gate_status=not-required`. Do not infer or auto-upgrade to Supervisor mode from task size, 第 5 项 route, playdown, previous context, or internal decomposition; task size only chooses the ordinary wizard route, habit mode, playdown plan/full execution, or a recommendation to restart with `-s` / `--supervisor`.


V5.8 removes the former browser UI, HTTP server, HTML/CSS/JS assets, browser opener helpers, browser-facing endpoints, and browser-launch shortcut surface from task-wizard. Supervisor evidence and session inspection now stays in CLI, session files, final reports, evidence index, and broker console commands. Manual worker result validate/stage/ingest/repair remains a CLI capability and must not be routed through any browser facade.

V8.0 adds `wuyong-runtime-foundation` as a shared infrastructure layer. It is not the old Supervisor / broker / bridge / worktree scheduler. Do not fake subagent evidence, do not write raw evidence into context, do not commit or push from worker agents, and do not claim completion without validation. Foundation raw artifacts belong under `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime`; project-local deterministic foundation code belongs under `<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation`.

Deterministic rule modules are the source for code-enforceable gates. Use `scripts/habit_gate.py`, `scripts/command_guard_engine.py`, `scripts/policy_decision_engine.py`, `scripts/path_boundary.py`, `scripts/verification_gate.py`, `scripts/wuyong_route_engine.py`, `wuyong-task-wizard/supervisor/protocol.py`, `wuyong-task-wizard/supervisor/session_summary.py`, and `wuyong-task-wizard/supervisor/safety.py` before relying on prose-only discipline. Their selftests must stay wired into `scripts/run_all_checks.py`.

For large tasks, prefer plan-only first. Use `wuyong-task-playdown` when the task needs serial planning, Worker handoff, evidence gates, recovery waves, or resumable multi-step execution.

When a route uses `wuyong-habit-full`, normalize to canonical `wuyong-habit + profile=full` and materialize runnable work units before any delegation. Lite / full / ultra use 2 / 4 / 8 baseline preferences, not unconditional hard floors. Actual effective count is bounded by ready work units, runtime capacity, risk, conflict, task ceiling and verification capacity. Real delegation is handled by `wuyong-runtime-foundation.spawn-driver`; if the host cannot provide real subagent evidence, mark the activation partial / blocked and do not substitute same-session role play.

For bug fixes, reproduce the bug first or explain why reproduction is not possible. Avoid speculative fixes.

## Repository boundaries

This repository only maintains root-level `wuyong-*` skill source registered in `wuyong-skill-versions.md`.

Do not create, restore, or search for non-`wuyong-*` local skill source. Do not vendor third-party skills. External skill information belongs in `EXTERNAL_SKILLS.md`, `upstream-audits/`, or `external-projects/`.

Version source of truth is the fenced JSON registry in `wuyong-skill-versions.md`, followed by each skill's `VERSION`. `registry/wuyong-skill-capabilities.json` is derived metadata.

## Claude Code behavior

Keep changes small and scoped. Preserve README as the first AI entry file; `AGENTS.md` and `CLAUDE.md` are short execution-rule files, not replacements for README.

Do not automatically commit or push. Do not run `git push --force`.

Do not write secrets, tokens, cookies, passwords, private keys, or private session material.

Do not put raw terminal output, terminal transcripts, screenshots, traces, raw logs, JSON dumps, or binary artifacts into Markdown context files.

Do not present role play inside one Claude session as real subagent evidence.

## Commands

Use the root healthcheck for repository-level validation:

```bash
python3 scripts/run_all_checks.py --mode quick
```

For broader validation, use the matching command:

```bash
python3 scripts/run_all_checks.py --mode full --format json
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/wuyong_skill_versions.py verify --check-installed
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
```

Only run install checks when the change or user request needs install validation:

```bash
python3 scripts/run_all_checks.py --include-install
python3 scripts/run_all_checks.py --include-current-install
```

## Editing rules

New repo-managed skills must follow `CUSTOM_SKILL_SPEC.md`: root-level `wuyong-*` directory, `SKILL.md`, `VERSION`, `skill.capability.json`, and `wuyong-skill-versions.md` registration.

If you modify skill files, capability metadata, generated registries, prompt packs, selftests, or validation scripts, run the corresponding selftests and registry checks.

When there is a diff, do a change impact review before final response. Confirm the diff is minimal, matches the user request, does not change public entry behavior, and does not broaden install or release behavior accidentally.

## Validation

Completion claims must include the validation commands actually run and their results.

If validation was not run, state `unverified`. If validation is partial, blocked, or failed, do not call it pass.

For documentation-only changes to `README.md`, `AGENTS.md`, or `CLAUDE.md`, `python3 scripts/run_all_checks.py --mode quick` is usually enough unless the content change touches registry, metadata, prompt packs, skill behavior, install logic, or selftest logic.

## Evidence and context

`CONTEXT_ROOT` is Markdown-only: summaries, handoffs, manifests, compressed observations, and artifact links.

`ARTIFACT_ROOT` stores raw evidence.

`KNOWLEDGE_ROOT` is proposal-first by default.

Do not write raw evidence into Markdown context. Do not write secrets anywhere. If evidence is missing, mark the claim unverified or blocked.

## Git and release branch policy

Work from the requested release branch when the user names one. Do not create a new branch unless the user gives a direct branch-creation command. If the user asks to work on a specific release branch, stay on that release branch instead of creating a protective or scoped branch by default. `main` is an allowed commit and push target when the user explicitly authorizes committing and pushing `main`; do not create a branch only to avoid `main`.

Default state is no commit and no push. Commit and push require explicit user authorization. A direct user instruction such as `commit`, `push`, or `commit and push main` counts as authorization for the named action(s); ask for extra confirmation only when scope is ambiguous, when commit and push were not both explicitly requested, or when the package would include unauthorized paths. Force push remains prohibited.

For fixes based on a `release/V*` branch, obey the Forward Sync Gate before touching higher release branches:

```bash
python3 scripts/wuyong_forward_sync.py plan --base <Vx.y>
```

Without confirmation, do not checkout, cherry-pick, write worktrees, commit, or push higher-version release branches.

If the user asks to continue a six-digit task number, do not execute directly. First run the task context resume / preflight protocol and only proceed after the resume gate is satisfied.

## Completion response

Final response should include:

- Summary of changes
- Files changed
- Validation commands and results
- Important decisions
- Risks / Unverified items

State explicitly when README remains the AI first entry, `wuyong-task-wizard` remains the only public entry, the main menu remains the authorized six-item menu with no seventh item added, and no third-party source was vendored.
