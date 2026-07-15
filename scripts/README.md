# Scripts

This directory contains deterministic local validation and rendering utilities for Wuyong Skill Cluster.

Primary entry points:

- `run_all_checks.py`: one-command local healthcheck used by CI; top-level checks and per-skill self-tests use bounded Python subprocess parallelism by default.
  Use `--include-frontend-build` or `WUYONG_HEALTHCHECK_INCLUDE_FRONTEND_BUILD=1` to include the optional codexmgr frontend build selftest in run mode, or `--require-frontend-build` / `WUYONG_HEALTHCHECK_REQUIRE_FRONTEND_BUILD=1` for strict mode.
- `run_all_checks_protected.py`: thin SafeNet-compatible launcher for `run_all_checks.py`; it prevents repo-local `.pyc` files from entering the protected-source Git fallback by using a random external owner directory and nested pycache with implicit bytecode writes disabled. It checks POSIX owner/mode and both post-creation identities. Normal and child-failure exits remove the claimed root; tampering fails closed, and recovery removes only the fixed path or a directly relocated same-identity child of the fixed temp root. Deeper/escaped relocations are ownership-ambiguous and preserved instead of recursively scanned. Setup calls no child/plugin code; an active same-identity actor racing the initial `mkdir`/identity read is explicitly outside this compatibility launcher's threat model. It supplies the canonical `--check-timeout-seconds 600` outer watchdog only when the caller has not provided a CLI/environment override (including an unambiguous argparse abbreviation); internal test timeouts and the canonical check plan are unchanged.
- `audit_skill_cluster.py`: structural audit plus optional selftest integrations.
- `wuyong_skill_versions.py`: registry and `VERSION` consistency checks.
- `render_prompt_pack.py`: prompt pack renderer with optional profile variables.
- `external_dependency_bootstrap.py`: trusted external provider detect / plan / install-missing / verify for Superpowers, CLI-Anything and Ralph Loop. `check|plan` are read-only；`ensure` 仅使用固定 trust anchors，并以 provider/root 跨进程租约覆盖重新检测到复验；目录发布与回滚绑定 atomic claim + nonce + directory identity，CLI installer 只写事务私有 `CODEX_HOME`；无法归属的 plugin/目录保留并报告 `ownership-unproven-preserved`；Superpowers 按 plugin 5.1.3 与 legacy v6.1.1 分离验版；所有外部命令 timeout 都终止整棵进程树并使用固定系统工具路径；Ralph 补装逐个校验完整 wheel 闭包并写入 `$CODEX_HOME/external-providers` 隔离 venv，不使用未锁定依赖或 user-site fallback。CI/自测可显式设置 `WUYONG_SKIP_EXTERNAL_DEPENDENCIES=1`，使平台 installer 保持无网络、无 provider 写入；普通安装默认仍为 `ensure`。
- `run_skill_slimming_selftest.py`: 在 quick 中以 2 路有界并发运行重构合同；包含外部 provider、Superpowers bridge、CLI 受控审计、安装副本与 autonomous host runner 回归。subprocess-heavy dispatcher 只跑 admission/deadline/budget/gate/resume 的 6 项 smoke，发布验证仍须单独运行完整 `py -3 test/test_autonomous_dispatcher.py`（23 项）。
- `wuyong_method_route_bridge.py`: additive provider-aware wrapper over the protected route engine; emits MethodPlan metadata without claiming provider execution.

Selftest entry points:

- `run_cluster_flow_selftest.py`: synthetic support-skill document flow.
- `run_execution_flow_selftest.py`: synthetic execution-skill document flow.
- `run_prompt_pack_selftest.py`: prompt pack index, structure, and rendering validation.
- `run_profile_selftest.py`: synthetic profile schema and rendering validation.
- `run_task_wizard_selftest.py`: synthetic task wizard classification and routing validation.
- `run_task_context_selftest.py`: task context root, resume, preflight, lease, and self-improving preflight validation.
- `run_self_improving_selftest.py`: correction/error/feature/reflection logging, HOT/WARM preflight, postflight counts, duplicate promotion, and redaction validation.
- `run_windows_platform_boundary_selftest.py`: static guard for Windows self-test Python launcher fallback and cross-platform worktree validation commands.
- `run_healthcheck_timeout_selftest.py`: structured per-check timeout validation for `run_all_checks.py`.
- `run_healthcheck_parallel_selftest.py`: bounded parallel healthcheck execution, worker reporting, and stable result ordering validation.
- `run_healthcheck_checklist_selftest.py`: validates healthcheck groups, raw quick/full compositions, defensive dedupe, and summary-only output keys.
- `run_discoverable_skill_source_selftest.py`: verifies discoverable skill installers read the registry source of truth, do not hard-code skill counts/names, and use a Python 3 resolver.
- `run_writer_system_migration_selftest.py`: verifies factual writing routes through `writer-system` / `Factual Writing Engine`, the retired technical writer skill is absent from discoverable registries,.
- `run_skill_map_consistency_selftest.py`: verifies `skill-map.md` discoverable skill inventory, internal module inventory, source-of-truth markers, and no-menu route wording stay aligned with the version and internal module registries.
- `run_codexmgr_package_data_selftest.py`: verifies codexmgr package data exposes `schema.sql` and `migrations/*.sql` through both `importlib.resources` and runtime DB paths.
- `run_codexmgr_package_wheel_selftest.py`: builds a no-deps codexmgr wheel in a temporary directory and verifies the non editable artifact contains `codexmgr/schema.sql` and `codexmgr/migrations/001_init.sql`; `CODEXMGR_REQUIRE_PACKAGE_WHEEL=1` makes missing wheel build capability fail instead of skip.
- `run_codexmgr_schema_snapshot_selftest.py`: verifies the migration-built SQLite schema matches `codexmgr/backend/codexmgr/schema.sql`.
- `run_codexmgr_api_test_helpers_selftest.py`: verifies codexmgr API selftests only `SKIP` for missing external TestClient deps, internal codexmgr import errors must fail, and reports synthetic coverage separately from real dependency loading.
- `run_codexmgr_web_localonly_selftest.py` / `run_codexmgr_api_security_selftest.py`: FastAPI TestClient checks for codexmgr local-only and API safety; missing external `codexmgr/backend[test]` deps default to `SKIP`, or fail with `CODEXMGR_REQUIRE_API_TEST_DEPS=1`.
- `run_codexmgr_frontend_build_selftest.py`: optional local frontend build check; defaults to existing `node_modules` + `npm run build`, `--run` or `CODEXMGR_RUN_FRONTEND_BUILD=1` runs `npm ci` first, and `--require` or `CODEXMGR_REQUIRE_FRONTEND_BUILD=1` makes missing prerequisites fail.
- `run_habit_runtime_contract_selftest.py`: end-to-end guard that cleanup must pass before habit-full agent evidence can activate execution.
- `run_context_observation_compressor_selftest.py`: deterministic observation compression validation, including `content_type` / `risk_level`, artifact-link gating, error preservation, seed rule compression, high-risk index-only behavior, JSON / NDJSON shape summaries, grep dedupe, uncovered big output blocking, JSONL events, and no raw giant body in Markdown.
- `run_context_observation_intake_selftest.py`: Observation Intake Layer validation, including raw ARTIFACT_ROOT routing, compressed CONTEXT_ROOT output, runtime-output ledger fields, secret redaction, preserved errors, and uncovered big-output blocking.
- `run_shared_memory_selftest.py`: `wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py` validation for shared-memory init, context item write, dedupe, evidence ref merge, agent findings, recall requests, HOT / WARM generation and COLD manifest.
- `run_context_budgeter_selftest.py`: `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/context_load_plan.py` validation for HOT-only resume, WARM profile matching, COLD index-only loading, forbidden summary items and profile-forced raw recall.
- `run_runtime_trace_context_events_selftest.py`: runtime-trace context compression / recall metadata event validation; raw payload events are rejected.
- `run_evidence_compression_gate_selftest.py`: Evidence Compression Gate validation for summary-only high-risk claims, raw evidence links, forbidden compression violations and missing evidence refs.
- `run_context_correction_proposal_selftest.py`: correction-memory proposal validation for “这个不能压缩”、no direct `AGENTS.md` / `SKILL.md` writes and closeout summary readability.
- `run_context_intelligence_e2e_selftest.py`: end-to-end runtime simulation for observation compression, shared-memory dedupe, Context Load Plan, playdown Worker dispatch, Evidence Compression Gate, correction proposal and Context Intelligence Closeout.
- `run_context_intelligence_rehearsal_selftest.py`: release-readiness rehearsal using temporary roots and current repository diff to verify preflight, high-risk index-only handling, shared-memory dedupe links, gate failure/pass, closeout decision and no repository pollution.
- `run_token_economy_gate_selftest.py`: command-before-output Token Economy gate validation for noisy command detection, manual-policy wrapper boundaries, secret redaction, and metadata-only JSON.
- `run_token_savings_closeout_gate_selftest.py`: closeout metrics gate validation for metadata-only token/context savings summaries and unavailable / not_needed / blocked statuses.
- `run_forward_sync_selftest.py`: release/V* upward sync target selection and user-confirmation gate validation.
- `validate_profile.py`: single profile validator.

Context Intelligence internal helper entry points:

- `context_observation_compressor.py --content-type <type> --risk-level <level>`: explicit observation classification override. Without these flags it auto-detects conservative `content_type` and `risk_level`.
- `context_intelligence_runtime.py preflight|agent-start|closeout`: internal runtime glue used by task-wizard / playdown / closeout to initialize shared-memory, emit load plans, prepare Worker context and summarize evidence gates.
- `wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py`: maintains `TASK_CONTEXT_ROOT/shared-memory/` summaries, indexes, links and dedupe metadata.
- `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/context_load_plan.py`: emits `Context Load Plan` from shared-memory and `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/profiles/context-policy/*.json`.
- `wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/scripts/evidence_compression_gate.py`: blocks high-risk summary-only claims and forbidden compression violations.
- `wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/context_correction_proposal.py`: writes proposal-only context correction records under `TASK_CONTEXT_ROOT/self-improving/`.

除明确记录的 `external_dependency_bootstrap.py --mode ensure` 安装入口外，这些脚本是离线、确定性的内部 helper，不创建公开任务入口。用户仍从 `wuyong-task-wizard` 开始任务；macOS/Linux 示例使用 `python3`，Windows 使用 `py -3`。所有 helper 都不得发布变更，并保持 raw evidence 不进入 `CONTEXT_ROOT` / `TASK_CONTEXT_ROOT`。
