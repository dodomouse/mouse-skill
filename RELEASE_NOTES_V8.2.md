# Release Notes V8.2

> 历史说明：本文件记录 V8.2 当时行为，已由 [RELEASE_NOTES_V9.0.md](./RELEASE_NOTES_V9.0.md) 取代。当前执行、测试、运行时与验收合同以 V9.0 和活跃 `SKILL.md` 为准。

V8.2 是工程化收敛 release：不新增公开 task-wizard 菜单项，不恢复旧 Supervisor / broker / bridge 控制面，不 vendor 第三方 skill 源码。目标是让 registry、安装器、健康检查、codexmgr、文档索引和 CI 都更可验证、更少漂移。

## Runtime Foundation Boundary

`wuyong-runtime-foundation` 仍是共享基础设施层，不是真实 runtime scheduler。它只能通过 Slice Contract、Policy Decision、Path Boundary、Runtime Observation Contract、Verification Gate 和相关 publish / ownership gates 使用。

- `runtime-core` 的 raw runtime artifacts 只写入 `ARTIFACT_ROOT`。
- `spawn-driver` 是 feature-gated delegation adapter；没有真实 host capability 时必须报告 `host_capability_required`。
- `worktree-adapter` 仍需显式 Policy Decision，不因 habit 或 playdown 自动获得 git/write 权限。
- `agent-result-cache` 记录 evidence inputs，不替代完成声明。
- `runner-primitives` 保持固定 deterministic primitives，不默认运行 AI 生成的任意脚本。
- `wuyong-habit` / `wuyong-workflow-runtime` 增加 Continuous Agent Refill contract：显式 full / ultra / workflow / multi-agent intent 会在当前 active slice 内维持 lite=2、full=4、ultra=8 或 adaptive target 的 agent pool；agent exit、post-wave、cleanup、critical-section exit 或 resume 后继续 refill，不能 refill 时必须输出 Downshift Record 和 `host_capability_required` 等原因。workflow 生成的 work units 会输出 habit planner 的 canonical 字段，completed / failed work units 不再重复 refill，verifier / auditor readonly wave 都参与 refill planning。

## codexmgr Boundary

codexmgr 继续是 local-only metadata UI 和 SQLite authority，不是新的执行入口。

- HTTP 边界限制为 localhost / loopback host 和本地 Origin / Referer；非本地 Host、client 或 mutating Origin 会被拒绝。
- SQLite 初始化以 `migrations/` 为执行源，`schema.sql` 作为当前 schema snapshot；`schema_meta` 记录 schema version 和已应用 migration，schema snapshot selftest 会校验两者结构一致。
- codexmgr 不提供 shell、git、tmux、browser、commit、push、spawn 或 kill 控制入口。
- control command payload 仍由 safety layer 拒绝 forbidden command type、raw payload 和 secret metadata。
- API security / web local-only selftests 只在外部 TestClient 依赖缺失时默认 `SKIP`；codexmgr 内部 import error 始终 `FAIL`，CI 通过 `CODEXMGR_REQUIRE_API_TEST_DEPS=1` 严格失败。
- backend package data 显式包含 `schema.sql` 和 `migrations/*.sql`；source/editable selftest 校验资源可读，wheel selftest 校验非 editable wheel artifact 也包含这些 SQL 文件。

## Discoverable Skill Registry

`wuyong-skill-versions.md` fenced JSON registry 是 repo-managed discoverable skill 的 source of truth。

- `scripts/wuyong_skill_versions.py names --format lines|json` 输出 registry 顺序的 skill 名称。
- Linux / macOS / Windows 根安装器从 registry 读取安装列表，不再维护硬编码 13 项数组；安装器只接受 Python 3 resolver。
- `scripts/wuyong_skill_sets.py` 也从 registry 派生 discoverable skill tuple，并由 selftest 防漂移。
- `audit_codex_skill_budget.py` 使用 registry count；legacy recommended discoverable count 只作为 advisory，不把当前 13 个 discoverable skills 判为错误。

## wuyong-loop-task Explicit Loop Facade

- 新增 `wuyong-loop-task` v0.1，作为显式调用的 Loop Task 设计入口：只在 `$wuyong-loop-task`、`使用 wuyong-loop-task` 或“把这个任务设计成 loop task”等明确语法下触发。
- 它只生成 loop task contract、state seed、iteration plan、maker/checker verification 和 workflow-runtime handoff；不执行 runner、不启动 agents、不自动后台、不新增 task-wizard 菜单项。
- Direct activation 已加入 capability validator allowlist，但 `public_entry=false`、`public_menu_visible=false`，普通长任务仍由 task-wizard Instruction Analysis 处理。
- no-vendor intake 记录在 `upstream-audits/loop-engineering-v260615/`，只保留来源、摘要、claim map 和本地采用决策，不复制 PDF 长段正文。
- 该 skill 不恢复旧 Supervisor / broker / bridge / browser UI / tmux worker pool，不创建 worktree，不 commit，不 push。

## Healthcheck And CI

- `.github/workflows/ci.yml` 的 push trigger 覆盖 `version/**`。
- full / full-install CI 使用 `--summary-only`，避免 JSON 输出淹没日志。
- `scripts/run_all_checks.py` 按 registry、skill、rule selftest、capability、internal module、codexmgr、runtime、observation、prompt render、legacy 和 install 分组组织检查。
- quick 模式保留关键、快速、确定性检查；full 模式保留完整覆盖，但检查名去重。
- 新增 checklist selftest，覆盖 quick/full/checklist 原始组合去重、防御性去重和 summary-only 输出契约。
- 本地 full healthcheck 默认不跑 codexmgr frontend build；需要时用 `--include-frontend-build` 或 `WUYONG_HEALTHCHECK_INCLUDE_FRONTEND_BUILD=1` 显式以 run 模式加入，也可用 `--require-frontend-build` / `WUYONG_HEALTHCHECK_REQUIRE_FRONTEND_BUILD=1` 启用 strict 模式。CI 的 frontend-build job 仍直接运行 `npm ci && npm run build`。

## Docs And Frontend

- `scripts/docs_list.py` 默认读取 `wuyong-task-wizard/internal-modules/registry.json`，索引 module `entry`、`references` 和 `templates`，并支持按 module id、summary、read_when 和 when_to_load 匹配。
- codexmgr frontend 拆分出 API client、types、data hook 和主要组件；`App.tsx` 保留 shell / tab / modal 组合逻辑。
- 前端自动刷新集中在 hook 内，使用 AbortController 和 stale request guard，保留手动刷新。
- frontend API client 对 `GET` / `HEAD` 默认不再加 `Content-Type`，减少 dev CORS preflight；runtime events 合并逻辑抽成纯函数并保留最新 500 条，避免长期运行后内存无界增长。
- frontend build selftest 默认只使用已有 `node_modules` 跑 `npm run build`；`--run` / `CODEXMGR_RUN_FRONTEND_BUILD=1` 执行 `npm ci` 后构建，`--require` / `CODEXMGR_REQUIRE_FRONTEND_BUILD=1` 把缺 Node/npm、缺 lockfile、安装或构建失败都视为失败。
- frontend package 将 Vite、TypeScript、React types 和 Vite React plugin 移入 `devDependencies`；launcher 只有在显式 `--install-frontend-deps` 时安装依赖，并优先使用 `npm ci`。

## Writer Quality Gates

- `wuyong-technical-writer` 增加 reader value、lede / thesis、claim map 和 article revision gates，要求技术文章先回答读者问题、明确中心论点和范围边界，并在涉及参数、比较、性能、合规或客户效果时保留可审查的 claim map。
- `wuyong-technical-writer` v0.2 升级为分阶段 Technical Writer Pipeline：先生成 source packet，再生成 article brief、thesis package、first draft、human prose rewrite、claim review、SEO / image package 和 final delivery；public article lint 会阻止 source packet、human prose gate、narrative flow gate 和 review artifact path 泄漏到公开正文。
- `wuyong-technical-writer` v0.3 增加 Article Evaluator / Rewrite Planner：先用规则 lint 拦截硬问题，再用固定 scorecard 评估读者价值、开头、论点、叙事、证据、语言、产品角色、SEO 和图片安全；非 publish-ready 时输出 rewrite plan，public article lint 会阻止 evaluator、rewrite plan 和 rewrite loop 内部字段泄漏到公开正文。
- `wuyong-novel-writer` 增加 scene tension、dialogue subtext、show-dont-explain、chapter hook 和 prose revision gates，要求章节在正文前有 scene beat，正文后有 prose revision summary，避免只有设定说明、解释性心理或无行动对白。
- 两个 writer 现在区分内部审稿包和读者可见正文：technical writer 支持 `review-package` / `public-article` / `publish-package`，novel writer 支持 `writer-package` / `manuscript` / `publish-package`，lint 会阻止 claim map、revision summary、Scene Beat、Audit Status 等内部字段泄漏到公开正文。
- 两个 writer 的新增 fixtures 均使用通用占位或原创匿名设定，不扩大公开入口，不新增 task-wizard 菜单项，不 vendor 第三方 prompt、workflow 或长文本。

## Upgrade Validation

推荐升级后运行：

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skills.py
python3 scripts/docs_list.py --match bugfix --json
python3 scripts/run_docs_list_selftest.py
python3 scripts/run_healthcheck_plan_selftest.py
python3 scripts/run_healthcheck_checkspec_selftest.py
python3 scripts/run_healthcheck_checklist_selftest.py
python3 scripts/run_discoverable_skill_source_selftest.py
python3 scripts/run_codexmgr_package_data_selftest.py
python3 scripts/run_codexmgr_package_wheel_selftest.py
python3 scripts/run_codexmgr_migration_selftest.py
python3 scripts/run_codexmgr_schema_snapshot_selftest.py
python3 scripts/run_codexmgr_api_test_helpers_selftest.py
python3 scripts/run_codexmgr_api_security_selftest.py
python3 scripts/run_codexmgr_frontend_build_selftest.py
python3 scripts/run_all_checks.py --mode quick --format json --summary-only
python3 -m pip install -e "codexmgr/backend[test]"
python3 codexmgr/scripts/codexmgr_selftest.py
(cd codexmgr/frontend && npm ci && npm run build)
python3 scripts/run_all_checks.py --mode full --format json --summary-only
python3 scripts/run_all_checks.py --mode full-install --format json --summary-only
```

## Known Risks And Follow-Up

- npm audit may report dependency vulnerabilities from the frontend dependency tree; V8.2 does not change runtime dependencies beyond classification and lockfile refresh.
- `docs_list.py` will warn for internal module docs that lack front matter; those warnings are intentional until module docs are normalized.
- codexmgr migrations are now the execution source; future schema changes must add ordered migration files and keep `schema.sql` snapshot aligned.
- CI summary-only output is intentionally compact; detailed diagnosis should be reproduced locally or captured by a future explicit artifact-upload workflow.
