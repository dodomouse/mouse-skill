# Wuyong Skill Provider Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** 在保持 `wuyong-task-wizard` 唯一公开生命周期、Wuyong 治理合同和 Verification Gate 权威不变的前提下，把通用工程方法委派给 Superpowers，加入默认 10 次的有界自动恢复，接入安全的 CLI-Anything 调试适配层，并让 mouse-skill 安装器自动检测和补装缺失的 Superpowers、CLI-Anything、Ralph Loop。

**Architecture:** 新增一个 no-vendor 外部 provider manifest 作为第三方身份和安装来源的唯一数据源；安装器通过确定性 Python bootstrap 做 detect → install-missing → verify，已存在 provider 不升级。Wizard 通过 MethodInvocation adapter 选择 Superpowers 或兼容 fallback，Wuyong 只保留 Policy/Path/Test Oracle/Verification/Publish 等治理 envelope。Workflow Runtime 新增持久化的 autonomous-loop policy/state machine；CLI-Anything 通过 provider-neutral handshake/run adapter 执行，Ralph Loop 当前仅做身份验证和兼容性集成，循环执行权仍属于 Wuyong runtime。

**Tech Stack:** Python 3、PowerShell、POSIX shell、JSON Schema、Markdown、Codex plugin CLI、Git、pipx/pip，以及现有 Wuyong route/workflow/verification 工具链。

**Approved design:** `C:\Users\admin\Desktop\wuyong-skill重构.html`（SHA256 `387D4A6CEDCBEFFCDB921B8F2273FB9166A205EFA24EB3DD7B115922F9A13C2F`）

## Global Constraints

- `wuyong-task-wizard` 仍是唯一 public entry；Superpowers、CLI-Anything、Ralph Loop 都不能创建第二个 Wuyong lifecycle。
- 第三方源码不得 vendored 到仓库；只允许在 `EXTERNAL_SKILLS.md`、`external-projects/`、`upstream-audits/` 保存来源、版本、审计和 provider manifest。
- 默认安装只补装缺失 provider；任何已识别安装都不得被自动升级、降级或覆盖。
- 运行 mouse-skill 安装器视为对这三个缺失依赖安装的授权；`--skip-external-dependencies` 必须完整关闭该副作用，check/plan 模式必须只读。
- provider 身份必须强校验：不能只凭同名命令或目录判断；检测到 `ralph` 同名冲突时不得把它写成 `ralph-loop` 已安装。
- Superpowers 优先使用 Codex 官方 marketplace 的 `superpowers@openai-curated`；兼容检测可接受既有官方 Superpowers skill tree，但不得因此自动改装或升级。
- CLI-Anything 使用 HKUDS 官方仓库、固定审计 tag/commit、仓库外临时 clone 和官方 Codex installer；不得执行 manifest 中任意字符串命令。
- Ralph Loop 使用 PyPI distribution `ralph-loop` 的已审计版本；缺失时只允许把逐个校验过 SHA256 的完整 wheel 闭包安装到 `$CODEX_HOME/external-providers` 隔离 venv，不使用未锁定依赖或 user-site fallback。当前上游主要监督 Claude Code，因此不得把 `ralph run` 自动接管 Codex/Wuyong 执行。
- 自动 loop 默认 `max_attempts=10`、`no_progress_limit=2`、`same_failure_limit=3`；每轮必须有 progress/evidence/failure fingerprint，未知结果恢复前标记 `unknown_outcome`。
- loop 不扩大原始写入、网络、Git、发布或凭据授权；commit/push/branch/worktree 永远需要原有独立授权。
- CLI 执行必须使用 argv + `shell=False`、固定 cwd/path boundary、timeout、artifact-only raw output、Policy Decision 和 postcondition verification。
- Verification Gate 是唯一 completion authority；provider、loop stop、CLI exit 0、worker summary 都只能成为 evidence input。
- 实现阶段不创建分支/worktree，commit/push 仅在后续收到直接授权后进入独立 Publish Package Gate；2026-07-15 用户已授权提交并 push 当前 `main`，force push 仍禁止。
- 所有行为变更执行 RED → GREEN → REFACTOR；测试根固定为 `<IMPLEMENTATION_ROOT>/test`。

## Implementation Notes（2026-07-14）

- `scripts/wuyong_route_engine.py`、`wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py` 与 `workflow_orchestrator.py` 是 SafeNet 保护文件，不能通过 UTF-8 patch 安全修改。本次保持其字节完全不变，分别新增 `scripts/wuyong_method_route_bridge.py`、`autonomous_workflow_bridge.py` 与 `autonomous_loop.py`；sidecar 先调用 v1 compatibility source，再追加 provider/recovery decision，且不能把 v1 block 改成 runnable。
- 既有安装 scope selftest 同样受保护，新增 `test/test_platform_external_dependency_integration.py` 覆盖参数剥离、只读模式早退、bootstrap-before-migration 与 repo scope；原安装回归仍作为最终长时 gate 运行。
- Ralph 安装从直接 version pin 加固为 `pip download --only-binary` → 完整 wheel 闭包逐项 audited SHA256 → `$CODEX_HOME/external-providers` 隔离 venv 内 `--no-index --no-deps` 安装，避免 manifest hash 成为未使用字段，也不回退到 user-site。
- 五个重叠 module 未物理删除；它们已瘦身为 Superpowers compatibility bridge。只有后续 shadow metrics 证明无 fallback 消费者后才允许单独提出 retire 变更。

## Execution Status（2026-07-15）

- Slice 1–6 的实现、聚焦测试、registry/version 同步、Change Impact Review 和独立 fresh-minimal 审查均已完成；独立审查最终结论为 Critical/Important/Minor findings 均为 0，spec compliance 与 code quality 均为 Pass。
- SafeNet 阻塞根因已确认：受保护跟踪器把正常 `.pyc` 的 NUL 字节误判为受保护源码，并为每个缓存文件触发两次失败的 `git cat-file` 回退，导致嵌套 CLI 启动超过原 30 秒夹具上限。未修改受保护跟踪器或内部语义超时；新增薄启动器 `scripts/run_all_checks_protected.py`，在仓库外创建随机、可证明归属的 `PYTHONPYCACHEPREFIX`，禁用隐式 bytecode 写入，再以固定 argv、`shell=False` 委派唯一权威 `scripts/run_all_checks.py`。无法证明归属或发生深层/逃逸搬移的目录一律保留并 fail closed。
- 最终聚焦回归为 `18/18 PASS`；quick gate 为 `passed=74, skipped=2`，full gate 为 `passed=161, skipped=2`，full-install gate 为 `passed=162, skipped=2`，其余 failed/partial/blocked/timeout/unverified 均为 0。`supervisor-result-ingest-selftest` 在 full/full-install 中分别耗时 `216.43s`、`223.48s` 并通过。
- Verification Gate 最终决定为 `PASS`。验证期间设置 `WUYONG_SKIP_EXTERNAL_DEPENDENCIES=1`，未安装或升级 Superpowers、CLI-Anything、Ralph；实现收口时 `commit_status=not_authorized`、`push_status=not_authorized`，随后用户于 2026-07-15 直接授权提交并 push 当前 `main`，发布动作须重新通过 Publish Package Gate。

## Slice 1 — External Provider Manifest and Installer Bootstrap

### Task 1: Define failing provider identity and installation tests

**Files:**

- Create: `test/test_external_dependency_bootstrap.py`
- Create: `external-projects/wuyong-external-capabilities.json`
- Create: `scripts/external_dependency_bootstrap.py`

- [x] 先写测试，覆盖 official plugin、legacy official skill tree、CLI-Anything skill root、pipx/pip Ralph distribution、同名 `ralph` 冲突、已安装不升级、缺失 provider 生成固定 install plan、安装失败 fail-closed、安装后重新验证。
- [x] RED：`py -3 test/test_external_dependency_bootstrap.py` 必须因模块/manifest 尚不存在而失败。
- [x] 实现只读 `check`、默认 `ensure`、`plan`/`--dry-run` 和 JSON 输出；runner、filesystem、platform 和 environment 必须可注入。
- [x] 所有 subprocess 都使用固定 argv、`shell=False`、timeout；只允许 manifest 中白名单 provider ID、URL、tag、distribution/version。
- [x] GREEN：运行新测试并确认没有真实网络或安装副作用。

### Task 2: Integrate bootstrap into three platform installers

**Files:**

- Modify: `install.ps1`
- Modify: `install.sh`
- Modify: `platform/windows/install.ps1`
- Modify: `platform/linux/install.sh`
- Modify: `platform/macos/install.sh`
- Modify: `scripts/run_install_scope_windows_selftest.py`
- Modify: `scripts/run_install_scope_selftest.py`

- [x] 先扩展安装作用域测试，验证默认调用 `ensure`、`--skip-external-dependencies` 不调用、`--check-external-dependencies` 只读、外部参数不会透传给单 skill installer。
- [x] RED：测试必须因当前 installer 没有 bootstrap 调用而失败。
- [x] 根 wrapper 先解析 check/plan/dry-run/skip，确保只读模式不会先执行 `migrate_visible_skills.py --apply`；普通安装仍保持 migration guard。
- [x] 平台 installer 在迁移 guard 后、安装 Wuyong skills 前调用 bootstrap；`--scope repo` 默认不做用户级外部安装并给出明确状态。
- [x] 外部 bootstrap 非零时默认停止安装；不得将 partial/missing 写成成功。
- [x] GREEN：Windows 自测通过；POSIX 脚本由静态/模拟 fixture 覆盖，并在可用 POSIX 环境运行原自测。

## Slice 2 — Superpowers Method Provider Adapter

### Task 3: Add MethodInvocation contract and deterministic routing

**Files:**

- Create: `wuyong-task-wizard/schemas/wuyong-method-invocation.schema.json`
- Create: `wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/MODULE.md`
- Create: `wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/README.md`
- Create: `wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/VERSION`
- Create: `wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/module.capability.json`
- Create: `wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/scripts/adapter.py`
- Create: `wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/references/method-provider-contract.md`
- Create: `test/test_external_method_adapter.py`
- Modify: `wuyong-task-wizard/SKILL.md`
- Modify: `wuyong-task-wizard/internal-modules/registry.json`
- Generate: `registry/wuyong-internal-module-capabilities.json`

- [x] 测试先定义 `phase`、`provider_id`、`provider_skill`、`provider_status`、`invocation_mode`、`wuyong_envelope`、`fallback`、`evidence` 和禁止权限扩张字段。
- [x] RED：缺少 adapter/schema 时失败。
- [x] 映射 brainstorming、planning、plan execution、TDD、debugging、review、verification、branch finishing、skill authoring 到精确 `superpowers:*` skill；installed+compatible 时选择 provider，missing/incompatible 时选择 Wuyong compatibility bridge。
- [x] Adapter 只生成可审计调用决策，不假装已经调用 skill，不运行任意 manifest command。
- [x] Wizard 文档规定 method provider 在 Wuyong envelope 内运行，provider 结果必须回到 Verification Gate。
- [x] GREEN：schema、routing、fallback、不可扩大 Git/路径权限的负例全部通过。

### Task 4: Collapse overlapping internal methods into compatibility bridges

**Files:**

- Modify: `wuyong-task-wizard/internal-modules/wuyong-bugfix-discipline/MODULE.md`
- Modify: `wuyong-task-wizard/internal-modules/wuyong-diagnose-loop/MODULE.md`
- Modify: `wuyong-task-wizard/internal-modules/wuyong-tdd-slice/MODULE.md`
- Modify: `wuyong-task-wizard/internal-modules/wuyong-codereview/MODULE.md`
- Modify: `wuyong-task-wizard/internal-modules/wuyong-verification-orchestrator/MODULE.md`
- Create: `test/test_superpowers_bridge_contract.py`

- [x] 测试先要求这些 module 只保留 Wuyong-specific envelope、provider mapping、fallback 和 evidence handoff，不再复制通用方法步骤。
- [x] RED：现有长篇重复流程触发失败。
- [x] 把现有 module 精简为薄桥；保留路径、policy、test oracle、artifact、human ownership、publish 和 verification 规则。
- [x] 不删除 module 目录；只有未来 shadow evidence 证明无 fallback 消费者后才允许物理移除。
- [x] GREEN：内部 module validation、routing consistency 和 bridge contract 通过。

## Slice 3 — Autonomous Bounded Loop

### Task 5: Implement autonomous loop policy/state machine

**Files:**

- Create: `wuyong-workflow-runtime/scripts/autonomous_loop.py`
- Create: `wuyong-workflow-runtime/templates/autonomous-loop-state.schema.json`
- Create: `wuyong-workflow-runtime/templates/autonomous-loop-state.schema.json.source`
- Create: `test/test_autonomous_loop_runtime.py`

- [x] 先测试默认 10 次、显式 override、same-failure=3、no-progress=2、success/blocked/max-attempts、30 秒 progress due、unknown outcome recovery、state hash/atomic resume、path escape 和不可逆 action 拒绝。
- [x] RED：模块不存在时失败。
- [x] 实现纯 classifier + persisted state transition；不 sleep、不后台 daemon、不执行 AI 生成脚本。
- [x] 每轮状态包含 oracle、maker/checker、attempt id、input hash、failure fingerprint、progress delta、evidence links、outcome certainty 和 next action。
- [x] Ralph compatibility 只进入 provider evidence；0.6.0 不得成为自动执行 backend。
- [x] GREEN：单元测试与 schema validation 通过。

### Task 6: Admit recoverable failures into loop automatically

**Files:**

- Modify: `wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py`
- Modify: `wuyong-workflow-runtime/scripts/workflow_orchestrator.py`
- Modify: `wuyong-loop-task/scripts/workflow_adapter.py`
- Modify: `test/test_loop_task_workflow_adapter.py`
- Modify: `scripts/run_workflow_runtime_loop_contract_selftest.py`
- Modify: `wuyong-workflow-runtime/SKILL.md`
- Modify: `wuyong-loop-task/SKILL.md`

- [x] 测试先定义：普通 executable final-goal route 携带默认 recovery policy；首次 recoverable failure 可从 control-only/contract-required 升级到 persisted bounded loop；权限/安全/用户决策阻塞不能循环。
- [x] RED：现有 explicit-only loop 和默认 3 次不满足新合同。
- [x] bridge 输出 `automatic_loop_decision`，新自动路径默认 10 次；保留显式 `wuyong-loop-task` 兼容语义和旧合同 reader。
- [x] orchestrator 只接受新 `managed-bounded-autonomous` mode 且要求 Policy/Path/Test Oracle/Verification/stop/circuit fields；其他 `automatic_execution=true` 仍拒绝。
- [x] crash/restart 在未知副作用时先 verify-before-replay；绝不自动重复 commit/push/发布/凭据 mutation。
- [x] GREEN：新旧 loop 测试、workflow selftest、route consistency 全部通过。

## Slice 4 — CLI-Anything Safe Debug Adapter

### Task 7: Add provider-neutral handshake and run contract

**Files:**

- Create: `wuyong-task-wizard/scripts/cli_provider_adapter.py`
- Create: `wuyong-task-wizard/schemas/wuyong-cli-invocation.schema.json`
- Create: `test/test_cli_provider_adapter.py`
- Modify: `wuyong-task-wizard/SKILL.md`

- [x] 先测试 missing/quarantined/ready、target/cwd/path boundary、argv validation、shell metacharacters as data、timeout、redaction、artifact output、postcondition command 和 Policy Decision。
- [x] RED：adapter 不存在时失败。
- [x] `handshake` 读取 provider status 和显式 target；`run` 只接受结构化 argv、固定 cwd、允许路径、timeout 和 artifact root。
- [x] CLI exit 0 只表示 observation candidate；postcondition/verifier 不通过时不得报告完成。
- [x] Wizard 只在系统/GUI/harness 调试确实需要时 lazy-load CLI-Anything，不把它变成 public entry。
- [x] GREEN：所有安全和执行模拟测试通过，无真实 CLI 调用。

## Slice 5 — Registries, Audit, Versions, and Documentation

### Task 8: Record no-vendor upstream contracts and current compatibility

**Files:**

- Modify: `EXTERNAL_SKILLS.md`
- Modify: `external-projects/registry.json`
- Create: `upstream-audits/wuyong-external-method-providers.md`
- Modify: `README.md`
- Modify: `WUYONG_SKILL_CLUSTER.md`

- [x] 更新为官方当前安装入口：Codex marketplace Superpowers、HKUDS bundled Codex installer、PyPI `ralph-loop`。
- [x] 明确 pinned/audited version、来源、license、自动安装边界、installed-no-upgrade、身份冲突和 rollback。
- [x] 删除/标记过时的 CLI-Anything `npx skills add` 与 `ralph-codex` 作为 canonical provider 的表述。
- [x] 文档明确内部 Wuyong loop 是执行 authority，Ralph 当前是兼容性依赖而非 Codex executor。

### Task 9: Version and generated registry synchronization

**Files:**

- Modify: `wuyong-task-wizard/VERSION`
- Modify: `wuyong-workflow-runtime/VERSION`
- Modify: `wuyong-loop-task/VERSION`
- Modify: `wuyong-skill-versions.md`
- Modify: relevant `skill.capability.json`
- Generate: `registry/wuyong-skill-capabilities.json`

- [x] 将 task-wizard、loop-task 分别提升到 `2.30`、`0.3`；workflow-runtime 保持受保护 release-readiness 支持的 `1.3`，并同步 capability/version registry。
- [x] 运行 capability sync/build 工具；生成 registry 不能作为手工 source of truth。
- [x] 运行版本、capability、trigger、routing 和 skill-map 一致性检查。

## Slice 6 — Pressure Tests, Review, and Verification Gate

### Task 10: Run focused RED/GREEN and regression matrix

- [x] 新增测试：external dependency bootstrap、method adapter、Superpowers bridges、autonomous loop、CLI provider adapter。
- [x] 回归测试：Windows/POSIX installer scope、route engine、forced workflow、workflow runtime、loop contract、Loop facade 38 tests、trigger/routing consistency。
- [x] 安全负例：同名 provider、manifest command injection、path escape、shell injection、unknown outcome replay、Git/publish authority expansion。
- [x] `git diff --check` 和所有相关 schema/registry checks 必须通过。

### Task 11: Run independent review and full repository gate

- [x] 使用 fresh-minimal reviewer context，独立检查需求覆盖、diff、测试映射、安全边界、版本和 no-vendor 合规。
- [x] 修复 review finding 时重新走目标 RED/GREEN；三次相同根因失败后停止并重新审视架构。
- [x] 运行 `py -3 scripts/run_all_checks_protected.py --mode full --format json --summary-only` 与 `--mode full-install`；原始输出只进入 `codex_artifact`。（实测分别为 `161 pass / 2 skip`、`162 pass / 2 skip`，其余终态均为 0。）
- [x] Verification Gate 建立 acceptance matrix，任何 missing/partial/blocked/unverified 不得标记 pass。（最终决定：`PASS`。）
- [x] Change Impact Review 覆盖 installer、subprocess、network install、parser/schema、workflow recovery、skill routing 和 installed skill generation。
- [x] 实现收口状态记录为 `commit_status=not_authorized`、`push_status=not_authorized`；后续直接授权作为独立 Publish Package Gate 处理，不追溯扩大实现阶段权限。

## Rollback Boundaries

| Slice | Rollback boundary |
| --- | --- |
| external bootstrap | installer `--skip-external-dependencies`；移除平台调用不影响已安装 Wuyong skill |
| method provider | adapter fallback 到现有 Wuyong compatibility bridge |
| autonomous loop | `automatic_loop_enabled=false`；显式 Loop facade 保持可用 |
| CLI adapter | provider quarantine；Wizard 回到普通 shell/runtime observation route |
| docs/version | 恢复上一版本 SKILL/VERSION 并重新生成 registry |

## Acceptance Matrix

| Requirement | Required evidence | Final status |
| --- | --- | --- |
| 唯一 Wizard lifecycle | capability/route/trigger tests | PASS |
| Superpowers 优先且 Wuyong envelope 不丢失 | MethodInvocation + bridge tests | PASS |
| 缺失三 provider 自动补装，已安装不升级 | bootstrap unit tests + platform installer tests | PASS |
| provider 身份不误判 | plugin/skill/distribution/collision negative tests | PASS |
| 默认自主执行和 10 次有界恢复 | bridge/orchestrator/autonomous-loop tests | PASS |
| no-progress 和 same-failure circuit breaker | state transition tests | PASS |
| crash 后未知结果不盲重放 | unknown-outcome resume tests | PASS |
| CLI-Anything 可用于安全调试 | handshake/run/postcondition tests | PASS |
| Ralph 不越权接管 Codex | compatibility/quarantine tests | PASS |
| Git、发布、路径和凭据权限不扩大 | security negative tests + diff review | PASS |
| completion 只由 Verification Gate 决定 | loop/workflow verification tests | PASS |
| no-vendor 和版本 registry 一致 | docs/registry/version/full checks | PASS |

## Execution Handoff

本计划在当前 session 使用 `superpowers:subagent-driven-development` 执行。Ultra 声明目标为 8；当前 host 总并发槽位为 4，本次只物化了 3 个互不写文件的只读调研单元，因此 `effective_target_agent_count=3`，`downshift_count=5`，原因是 `runtime_capacity`。实现写入由主 agent 串行完成，最终代码审查交给独立 reviewer。未获得 branch/worktree 授权；commit/push 在实现收口后由用户单独直接授权，并受 Publish Package Gate 约束。
