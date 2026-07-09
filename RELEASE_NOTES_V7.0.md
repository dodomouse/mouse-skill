# RELEASE_NOTES_V7.0

## Scope

V7.0 是 release hygiene、codexmgr correctness、安全边界和 CI 覆盖补强版本，不改变公开入口。公开入口仍然只有 `wuyong-task-wizard`，codexmgr 仍是 local-only runtime metadata/control plane，不提供 shell、git、tmux、browser、write、test、commit 或 push 执行入口。

本版本重点覆盖：

- 修正 release/V7.0 中残留的 V4.3 / V6.2 误导性发布表述。
- 保持 V6.2 历史引入 codexmgr 的事实，同时明确 V7.0 当前能力边界。
- 修复 codexmgr secret scan 对 token metrics 的误伤。
- 修复 requeue 后旧 `run_id` / `result_id` 和 inline result 残留。
- 增加 reserved / running lease 过期回收的最小机制。
- 统一前端对后端已解码 `*_json` 字段的兼容处理。
- 修复 settings 页面 WAL / busy_timeout / foreign_keys 显示映射。
- 为 mutating API 增加 Origin / Referer 基础防护。
- 在 CI 中补充 codexmgr frontend build。
- 增加 `wuyong-codereview` V0.3 code-map 消费协议和 deterministic synthetic selftest；不新增公开入口，不扫描真实项目，不写真实 `.code-map`。
- 增加 `wuyong-code-map` V0.4 项目 `.code-map` 实例协议、授权模板、只读扫描计划、diff-to-node 候选映射和 synthetic-project selftest；候选默认未验证，不访问 project-specific，不扫描真实项目，不写真实 `.code-map`。
- 增加 `wuyong-code-map` V0.5 最小静态图谱构建器，把 synthetic scan-plan JSON 转为 code-map JSON / JSONL / SQLite，并验证可被 impact / behavior / codereview context 消费；所有生成节点和边默认未验证。

## Slice-first Public Menu Stabilization

V7.0 同步稳定 slice-first task-wizard source of truth：

- 新增并稳定 `wuyong-slice-contract`，所有 task-wizard route 先落到 Slice Contract。
- `wuyong-task-wizard` 默认公开主菜单固定为 6 项：健康检查、修 bug、分析代码、小任务、大任务、承接已有 Codex / 无上下文任务。
- Agent-friendly scaffold 不是默认菜单项，只能由 explicit optional gate 触发；默认只允许 plan / contract，scaffold 前必须另行确认写入边界。
- Commit / push / PR / publish 不是默认菜单项，只能由 explicit optional gate 触发。
- `push requires separate confirmation`；菜单选择或 publish gate 进入本身不授权 push。
- `scripts/wuyong_route_engine.py` 从 public route 中移除旧第 7 / 第 8 项，并对旧选择返回 `legacy-menu-item-removed`。
- Route engine 默认输出 `route_slice_template` 和 contract metadata，而不是 long required skill chain。
- Legacy previous behavior before adaptive concurrency：`wuyong-habit-lite` 曾使用 single-agent 默认，不强制 `spawn_agent`。
- `wuyong-habit-full` 只在用户确认 long/playdown execution 后启用。
- No verification means no done；failed / blocked / unverified / out_of_scope stops pipeline。
## Source Of Truth

- 公开入口和执行约束：`README.md`、`AGENTS.md`
- repo-managed skill 版本源：`wuyong-skill-versions.md` fenced JSON registry 和各 skill 的 `VERSION`
- codexmgr SQLite schema：`codexmgr/backend/codexmgr/schema.sql`
- codexmgr runtime 行为：`codexmgr/backend/codexmgr/services/runtime_db.py`
- codexmgr local-only web boundary：`codexmgr/backend/codexmgr/app.py`
- CI 验证入口：`.github/workflows/ci.yml`、`scripts/run_all_checks.py`

## Migration And Compatibility

- 不新增公开 skill 入口，不新增 task-wizard 默认菜单项。
- codexmgr database 仍使用 `schema.sql` 的 `CREATE TABLE/INDEX IF NOT EXISTS` 初始化路径；本版本仅增加 lease expiry index，兼容已有 SQLite 数据库。
- requeue 后历史 `task_results` 保留在 results 列表中，但会与当前 queue item 解除 `queue_id` 关联，避免被前端当作当前任务结果。
- 前端继续接受旧字符串型 `*_json` 字段，同时兼容后端 `row_dict()` 已解码的 array/object 字段。
- Origin / Referer 防护允许空 Origin 以兼容本地 CLI / TestClient；存在 Origin / Referer 时只允许 `127.0.0.1` / `localhost` backend origin 和显式配置的 dev frontend origin。

## Validation Commands

发布前至少运行：

Release gate 必须明确覆盖三平台：Windows PowerShell 使用 `py -3`，macOS / Linux 使用 `python3`。如果 CI 强制运行 full 或 full-install，对应命令属于 release gate，不作为可选建议。

Windows PowerShell：

```powershell
py -3 scripts\wuyong_skill_versions.py verify
py -3 scripts\validate_skill_capabilities.py
py -3 scripts\build_skill_capability_registry.py --check
py -3 scripts\run_route_engine_selftest.py
py -3 scripts\run_task_wizard_selftest.py
py -3 scripts\run_code_map_selftest.py
py -3 scripts\run_code_map_project_scan_plan_selftest.py
py -3 scripts\run_code_map_static_graph_builder_selftest.py
py -3 scripts\run_codereview_selftest.py
py -3 scripts\run_codereview_code_map_integration_selftest.py
py -3 scripts\audit_skill_cluster.py
py -3 scripts\run_all_checks.py --mode quick --format json --summary-only
py -3 scripts\run_codexmgr_schema_selftest.py
py -3 scripts\run_codexmgr_queue_selftest.py
py -3 scripts\run_codexmgr_web_localonly_selftest.py
py -3 scripts\run_codexmgr_start_scripts_selftest.py
py -3 scripts\run_codexmgr_control_command_selftest.py
py -3 scripts\run_all_checks.py --mode full --format json --summary-only
py -3 scripts\run_all_checks.py --mode full-install --format json --summary-only
py -3 scripts\wuyong_skill_versions.py verify --check-installed
Set-Location codexmgr\frontend; npm ci; npm run build; Set-Location ..\..
```

macOS / Linux：

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_route_engine_selftest.py
python3 scripts/run_task_wizard_selftest.py
python3 scripts/run_code_map_selftest.py
python3 scripts/run_code_map_project_scan_plan_selftest.py
python3 scripts/run_code_map_static_graph_builder_selftest.py
python3 scripts/run_codereview_selftest.py
python3 scripts/run_codereview_code_map_integration_selftest.py
python3 scripts/audit_skill_cluster.py
python3 scripts/run_all_checks.py --mode quick --format json --summary-only
python3 scripts/run_codexmgr_schema_selftest.py
python3 scripts/run_codexmgr_queue_selftest.py
python3 scripts/run_codexmgr_web_localonly_selftest.py
python3 scripts/run_codexmgr_start_scripts_selftest.py
python3 scripts/run_codexmgr_control_command_selftest.py
python3 scripts/run_all_checks.py --mode full --format json --summary-only
python3 scripts/run_all_checks.py --mode full-install --format json --summary-only
python3 scripts/wuyong_skill_versions.py verify --check-installed
cd codexmgr/frontend && npm ci && npm run build
```

## Known Risks

- `heartbeat()` / `write_progress()` 本轮未实现 lease 自动续期；长任务仍应在 Worker 侧按既有节奏推进，并在后续版本补最小安全续租规则。
- `codexmgr/backend/codexmgr/db.py` 当前仍以 `schema.sql` 初始化为主，没有完整 migration runner；如果后续需要表结构迁移，必须新增旧 schema migration selftest。
- `scripts/run_all_checks.py` 仍较大；后续可拆 `healthcheck_registry.py`，用 `CheckSpec` tags 生成 quick / full / full-install。
- `codexmgr/frontend/src/App.tsx` 仍是单文件主应用；后续可拆 api / types / hooks / views / components，但 V7.0 不做架构性拆分。
- `scripts/run_task_context_selftest.py` 和 `scripts/run_supervisor_control_plane_selftest.py` 是 smoke-level checks；它们不验证完整 runtime behavior，release readiness 不能只依赖 py_compile smoke tests。完整行为覆盖必须由单独 selftests / integration tests 提供。

## Release Checklist

- [ ] 当前分支为 `release/V7.0`。
- [ ] README / AGENTS 中公开入口仍只有 `wuyong-task-wizard`。
- [ ] CI step 名称不再误写 V4.3。
- [ ] CI 覆盖三平台 Python healthcheck。
- [ ] CI 在 ubuntu-latest 覆盖 codexmgr frontend `npm ci` 和 `npm run build`。
- [ ] codexmgr local-only 边界未新增公网、shell、git、tmux、browser、write、test、commit、push 能力。
- [ ] secret scan 允许 token metrics，仍拦截敏感 token 字段和高置信 secret value。
- [ ] requeue 后当前 task 不再显示旧 result，历史 result 仍可查。
- [ ] reserved lease 过期可回收为 queued，running lease 过期不会静默通过或直接重跑。
- [ ] 运行本文件列出的 validation commands 并记录结果。

## Evidence Template

```markdown
## V7.0 Release Evidence

- Branch:
- Commit:
- CI run:
- Validation date:
- Operator:

### Commands

| Command | Result | Notes |
|---|---|---|
| `py -3 scripts\wuyong_skill_versions.py verify` |  | Windows PowerShell |
| `py -3 scripts\validate_skill_capabilities.py` |  | Windows PowerShell |
| `py -3 scripts\build_skill_capability_registry.py --check` |  | Windows PowerShell |
| `py -3 scripts\run_route_engine_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_task_wizard_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_code_map_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_code_map_project_scan_plan_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_code_map_static_graph_builder_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_codereview_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_codereview_code_map_integration_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\audit_skill_cluster.py` |  | Windows PowerShell |
| `py -3 scripts\run_all_checks.py --mode quick --format json --summary-only` |  | Windows PowerShell |
| `py -3 scripts\run_codexmgr_schema_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_codexmgr_queue_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_codexmgr_web_localonly_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_codexmgr_start_scripts_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_codexmgr_control_command_selftest.py` |  | Windows PowerShell |
| `py -3 scripts\run_all_checks.py --mode full --format json --summary-only` |  | Windows PowerShell |
| `py -3 scripts\run_all_checks.py --mode full-install --format json --summary-only` |  | Windows PowerShell |
| `py -3 scripts\wuyong_skill_versions.py verify --check-installed` |  | Windows PowerShell |
| `Set-Location codexmgr\frontend; npm ci; npm run build; Set-Location ..\..` |  | Windows PowerShell |
| `python3 scripts/wuyong_skill_versions.py verify` |  | macOS / Linux |
| `python3 scripts/validate_skill_capabilities.py` |  | macOS / Linux |
| `python3 scripts/build_skill_capability_registry.py --check` |  | macOS / Linux |
| `python3 scripts/run_route_engine_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_task_wizard_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_code_map_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_code_map_project_scan_plan_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_code_map_static_graph_builder_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_codereview_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_codereview_code_map_integration_selftest.py` |  | macOS / Linux |
| `python3 scripts/audit_skill_cluster.py` |  | macOS / Linux |
| `python3 scripts/run_all_checks.py --mode quick --format json --summary-only` |  | macOS / Linux |
| `python3 scripts/run_codexmgr_schema_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_codexmgr_queue_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_codexmgr_web_localonly_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_codexmgr_start_scripts_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_codexmgr_control_command_selftest.py` |  | macOS / Linux |
| `python3 scripts/run_all_checks.py --mode full --format json --summary-only` |  | macOS / Linux |
| `python3 scripts/run_all_checks.py --mode full-install --format json --summary-only` |  | macOS / Linux |
| `python3 scripts/wuyong_skill_versions.py verify --check-installed` |  | macOS / Linux |
| `cd codexmgr/frontend && npm ci && npm run build` |  | macOS / Linux |

### Residual Risk

-

### Rollback / Recovery

-
```
