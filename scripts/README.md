# Scripts

This directory contains deterministic local validation and rendering utilities for Wuyong Skill Cluster.

Primary entry points:

- `run_all_checks.py`: one-command local healthcheck used by CI; top-level checks and per-skill self-tests use bounded Python subprocess parallelism by default.
  Use `--include-frontend-build` or `WUYONG_HEALTHCHECK_INCLUDE_FRONTEND_BUILD=1` to include the optional codexmgr frontend build selftest in run mode, or `--require-frontend-build` / `WUYONG_HEALTHCHECK_REQUIRE_FRONTEND_BUILD=1` for strict mode.
- `audit_skill_cluster.py`: structural audit plus optional selftest integrations.
- `wuyong_skill_versions.py`: registry and `VERSION` consistency checks.
- `render_prompt_pack.py`: prompt pack renderer with optional profile variables.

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

These scripts are offline and deterministic internal helpers, not a new public user entry. Users still start tasks through `wuyong-task-wizard`. On macOS / Linux examples use `python3`; on Windows use `py -3` with the same script path. The helpers do not access the network, do not publish changes, and keep raw evidence out of `CONTEXT_ROOT` / `TASK_CONTEXT_ROOT`.
