# Scripts

本目录包含 Wuyong Skill Cluster 的确定性本地验证、渲染和运行时辅助脚本。

Wizard 的脚本合同面向强 Agent 编码模型：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

脚本只支撑 `Instruction Analysis`、`Risk Classification`、`Authorization Boundary`、`Optional Runtime Admission`、`Verification Gate` 和 `Final Reporting`。技术分析与实现仍由原生模型完成；Direct Execution 不生成计划、例行确认或 runtime artifact。

Primary entry points:

- `run_all_checks.py`: one-command local healthcheck used by CI; top-level checks and per-skill self-tests use bounded Python subprocess parallelism by default.
- `run_wizard_scope_lock_selftest.py`: validates the lightweight Scope Lock reason vocabulary, Changed File mapping, Dirty/no-touch protection, and material expansion decisions.
- `sync_scope_guard_runtime.py`: materializes the canonical Scope Guard and Git Scope implementation into deployed Runtime assets; `--check` enforces byte-for-byte SHA-256 consistency.
  Use `--include-frontend-build` or `WUYONG_HEALTHCHECK_INCLUDE_FRONTEND_BUILD=1` to include the optional codexmgr frontend build selftest in run mode, or `--require-frontend-build` / `WUYONG_HEALTHCHECK_REQUIRE_FRONTEND_BUILD=1` for strict mode.
- `run_all_checks_protected.py`: thin SafeNet-compatible launcher for `run_all_checks.py`; it prevents repo-local `.pyc` files from entering the protected-source Git fallback by using a random external owner directory and nested pycache with implicit bytecode writes disabled. It checks POSIX owner/mode and both post-creation identities. Normal and child-failure exits remove the claimed root; tampering fails closed, and recovery removes only the fixed path or a directly relocated same-identity child of the fixed temp root. Deeper/escaped relocations are ownership-ambiguous and preserved instead of recursively scanned. Setup calls no child/plugin code; an active same-identity actor racing the initial `mkdir`/identity read is explicitly outside this compatibility launcher's threat model. It supplies the canonical `--check-timeout-seconds 600` outer watchdog only when the caller has not provided a CLI/environment override (including an unambiguous argparse abbreviation); internal test timeouts and the canonical check plan are unchanged.
- `audit_skill_cluster.py`: structural audit plus optional selftest integrations.
- `wuyong_skill_versions.py`: registry and `VERSION` consistency checks.
- `render_prompt_pack.py`: prompt pack renderer with optional profile variables.
- `run_skill_slimming_selftest.py`: 在 quick 中以 2 路有界并发运行精简合同，覆盖强模型 metadata、Wizard 六职责、Direct 零产物、原生测试发现、高风险 Review、独立 work unit 并发和单 Agent fallback。subprocess-heavy dispatcher 只运行 admission/deadline/budget/gate/resume smoke；发布验证仍须运行对应完整测试。
- `run_strong_model_wizard_residual_selftest.py`: 检查活跃合同不再恢复固定菜单、认知型 helper、Direct 计划/确认/artifact 或已删除的旧方法执行链。
- `run_verification_gate_selftest.py`: 校验 Acceptance–Evidence 映射、完整退出码判断，以及 `pass|partial|blocked|unverified|waived_by_user` 完成状态。

Selftest entry points:

- `run_cluster_flow_selftest.py`: synthetic support-skill document flow.
- `run_execution_flow_selftest.py`: synthetic execution-skill document flow.
- `run_prompt_pack_selftest.py`: prompt pack index, structure, and rendering validation.
- `run_profile_selftest.py`: synthetic profile schema and rendering validation.
- `run_task_wizard_selftest.py`: synthetic task wizard classification and routing validation.
- `run_strong_model_wizard_residual_selftest.py`: strong-model baseline、六职责、Direct 零开销、原生测试发现、风险 Review 与 runtime fallback 残留检查。
- `run_verification_gate_selftest.py`: acceptance、命令、完整 exit code 和 evidence 的确定性完成判定。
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
- `wuyong-task-wizard/internal-runtime/test-evidence/`: 发现项目原生 `tests/`、`test/`、语言测试惯例、构建配置和 runner，记录 Source/Test Mapping、命令、完整退出码、Evidence 与 waiver；不规定统一测试根。

这些脚本是离线、确定性的内部 helper，不创建公开任务入口。用户仍从 `wuyong-task-wizard` 开始任务；macOS/Linux 示例使用 `python3`，Windows 使用 `py -3`。所有 helper 都不得自行发布变更，并保持 raw evidence 不进入 `CONTEXT_ROOT` / `TASK_CONTEXT_ROOT`。work-unit 拆分和调度只发生在 Optional Runtime Admission 后；宿主无真实 subagent 能力时默认回退单 Agent 连续执行。
