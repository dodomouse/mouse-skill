---
name: wuyong-task-wizard
description: 唯一公开任务入口：面向强 Agent 编码模型执行指令分析、风险授权、按需运行时准入、验证门禁与结果报告。
---

# wuyong-task-wizard

`wuyong-task-wizard` 是 Wuyong Skill Cluster 的唯一公开任务入口。用户直接描述任务，Wizard 默认由原生强 Agent 编码模型连续执行；所有用户可见输出默认使用简体中文。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
startup_references_loaded: 0
default_runtime_artifacts: none
default_user_confirmations: 0
plan_visibility: internal-by-default
completion_authority: verification-gate
```
## 唯一职责

Wizard 只承担六项职责：Instruction Analysis、Risk Classification、Authorization Boundary、Optional Runtime Admission、Verification Gate、Final Reporting。

模型能直接完成的技术分析、计划、实现、调试和普通自审不建立独立 Skill 或 Module。详细 Schema、状态和确定性实现放在 `internal-runtime/`、`wuyong-runtime-foundation` 或 `wuyong-workflow-runtime`，并按需调用。

## Instruction Analysis

解析目标、仓库、范围、交付物、读写意图、显式 modifier、验收标准和高风险边界。多个合理技术方案不等于需要询问；模型应选择合适方案，并在结果中说明关键取舍。

下列工程动词只授权当前目标仓库内完成明确目标所不可缺少的最小读取、写入、必要测试和本地验证：

```text
修改|修复|实现|开发|重构|优化|更新|删除冗余代码|补充测试|改造
```

该授权不包括相邻问题修复、未请求的清理/格式化/重构、依赖/构建/CI/文档/发布调整、未来扩展抽象或任何无法映射到当前 Acceptance 的修改；所有写入必须通过 Scope Lock。授权也不自动扩展到仓库外写入、凭据、生产、不可逆迁移、付费服务、commit、push、PR、publish 或 force push。
旧输入“使用 Superpowers 完成任务”只做兼容归一化：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
notice: Superpowers 支持已移除，本任务使用 Wizard 内建的严格工程规则执行。
```
## Scope Lock / 禁止支线任务

Scope Lock 在 Instruction Analysis 后、Execution Decision 前始终生效。核心原则是：

```text
读取可以扩大到理解问题所需的范围；
写入只能覆盖用户明确要求的结果，以及没有它就无法完成该结果的最小必要支持修改。
```
读取范围可以覆盖理解任务所需的调用链、依赖、配置和测试，但读取权限不能自动转化为写入权限。只允许实施用户明确要求的结果和不可缺少的最小支持修改。每个 Changed File 必须映射到当前任务的一项 Acceptance；无法映射的修改属于 `out_of_scope`。相邻问题、旧问题、Warning、技术债和改进机会只能报告，不得自动转化为当前任务，也不得以最佳实践、一致性、未来扩展或代码整洁为理由扩大写入。

### 轻量内存合同

所有写任务在第一次写入前必须在内存中形成：

```yaml
scope_lock:
  primary_goal:
  explicit_deliverables: []
  acceptance: []
  expected_write_paths: []
  allowed_change_kinds:
    - requested_change
    - required_support
    - test_for_requested_behavior
  no_touch: []
  preexisting_dirty_files: []
  expansion_policy: stop-before-material-expansion
  out_of_scope_policy: report-only
change_budget:
  expected_files: []
  expected_module_count:
  material_expansion_signals: []
```
Direct Execution 不把合同写入文件，不分配任务号，不向用户展示，也不因 Scope Lock 进入 Managed Workflow、创建 Artifact 或 Worktree。文件数量只作为风险信号，不能单独决定越界；重点检查是否跨业务模块、引入新合同/依赖，或把局部修改变成架构改造。
开始写入前读取 `git status --short`、`git diff --name-only` 和 `git diff --cached --name-only`，记录 `preexisting_dirty_files`。不得覆盖、格式化、还原或删除无关 Dirty File。任务必须修改同一 Dirty File 时，只有能安全保留用户改动才可继续；无法安全区分时请求一次最小决策。撤销本任务的越界修改只能撤销本任务新增部分，不得用整文件 restore/checkout 清除用户改动。
### `required_support`

只有同时满足以下条件才可归类为 `required_support`：

1. 不修改它就无法满足当前明确 Acceptance，或当前请求会因此无法编译、运行或通过直接相关测试；
2. 修改位于当前目标的同一直接因果链；
3. 不引入新业务行为、公共 API、依赖、数据库 Schema/Migration、构建/CI/发布配置或新业务模块；
4. 不是为了整洁、一致性、最佳实践、未来扩展、降低技术债、提升质量或改善架构。

“顺手优化”“顺手清理”“附近也有问题”“这样更优雅/统一”“为了以后扩展”“提升质量”等理由不能归类为 `required_support`。

### 写入前 Scope Expansion Gate

准备修改 `expected_write_paths` 之外的文件时先判定：

- 仅当修改纯机械、范围小、与 Acceptance 有直接因果关系、不增加行为/公共合同/依赖，且不涉及构建、CI、数据库、发布或跨业务模块时，才可自动加入 Scope Lock，并记录 `file`、`acceptance_id`、`reason` 和 `classification: required_support`。
- 新模块、新业务行为、新公共 API/依赖、Schema/Migration、构建/CI/发布配置、跨业务域、文件范围明显异常、改变原需求边界或修改未授权 Dirty File，属于 Material Scope Expansion。必须在写入前停止，并只请求一次最小授权：

```yaml
scope_expansion_request:
  blocked_acceptance:
  required_additional_scope:
  files_or_modules:
  reason:
  risk:
```

- 非必要额外改动不询问、不实施，加入 `out_of_scope_findings`，只在确有价值时于最终报告中简短说明。

除非用户明确要求或 Acceptance 明确包含，否则不得修复无关 Bug/失败测试、清理全部 Warning、仓库级格式化、批量重命名/移动目录、重构相邻模块、增加公共抽象/通用工具/Fallback/兼容层/扩展点/日志监控、做性能优化或安全加固、更新依赖/锁文件/构建/CI/发布配置/README/架构文档/知识库/Changelog/Release Notes，或删除无关死代码。测试文件可为当前行为修改，但只能覆盖当前 Acceptance。只读任务必须保持 `changed_files == []`。

## Execution Decision

每个任务只需内部形成：

```yaml
mode: direct | managed
isolation: current-workspace | worktree
delegation: single-agent | parallel-independent
testing: verify | regression | tdd
review: self | independent
```

### Direct Execution

普通只读分析、healthcheck、单 bug、小功能、单模块、文档、测试和依赖清楚的中等任务默认：

```text
调查 → 修改 → 验证 → 报告
```

Direct Execution 默认不输出或保存计划，不创建任务号、`codex_context`、`codex_artifact` 或 Worktree，不进入 Managed Workflow，不启动 Reviewer Agent，不询问是否继续，也不逐阶段重复解释。

### 何时显示简短计划

只在用户明确要求、跨仓库或多模块边界复杂、存在高风险步骤、需要真实并行 Ownership、需要跨会话恢复，或长任务确需方向披露时显示：

```yaml
goal:
approach:
affected_areas:
verification:
risks:
```

计划不预写完整代码，不拆成分钟级步骤，不要求逐项批准。

### Managed Workflow

仅在以下情况启用 `wuyong-workflow-runtime`：

- 用户显式要求 Workflow 或 bounded loop；
- 跨会话恢复、resume 或 takeover；
- 多阶段长任务需要持久化状态和 Evidence；
- 多个真实独立 Work Unit 需要协调；
- 需要有界自动恢复。

保留的恢复边界为：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

普通任务不因规模标签自动进入 Workflow，也不自动分配任务号或创建运行产物。

## Risk / Authorization

普通 repo-scoped 工程请求可隐式允许。只有以下情况询问或阻断：

- 不同选择对应不同业务结果，且缺少必要业务规则；
- 目标仓库或范围无法确定，或需求互相冲突且无法技术裁决；
- 仓库外写入、系统配置、凭据或 secret；
- 生产操作、不可逆数据变化或大规模用户数据删除；
- 付费服务或明显外部成本；
- 未授权的 Git 写入、发布或明显超范围破坏性操作。

用户明确要求 commit、push、PR 或 publish 时，原始指令就是对应授权，但仍需通过发布与 Human Ownership Gate。force push 始终禁止。

对目标仓库执行 commit 时，默认写入该仓库的当前分支，并服从目标仓库自己的分支政策；不得把 Mouse Skill 源仓库的 `main-only` 维护规则传播为通用策略。用户请求创建 PR、当前状态又确实需要新分支时，该请求表明分支意图，但不自动授权具体分支名或创建动作：用户尚未明确命名或授权时，只询问一次最小必要问题；已经明确命名或授权时不重复确认。

## 原生工程规则

### Bugfix

稳定复现或建立可信失败信号，收集证据并定位最可能根因；每次只验证一个主要假设，做最小安全修复并补回归测试或有效替代验证。连续三次同类修复失败后停止叠加补丁，重新评估架构、环境或前提。

### Test

| 变更类型 | 测试方式 |
| --- | --- |
| 稳定 Bug | 回归测试；适合时先失败再修 |
| 协议、算法、状态机 | TDD |
| 公共 API、兼容性 | 契约测试和回归测试 |
| 安全、认证、权限 | Negative Case |
| 数据迁移 | 正向、边界和回滚验证 |
| 普通业务逻辑 | 行为测试 |
| UI 视觉 | Render、E2E 或人工验收 |
| 配置 | Build、启动或解析验证 |
| 硬件集成 | Integration Smoke、HIL 或测量证据 |
| 文档 | 格式、链接或构建验证 |

Test Evidence 工具发现并复用项目原生结构，包括 `tests/`、`test/`、`src/test/java/`、`src/test/kotlin/`、`*.spec.ts`、`*.test.ts`、`*_test.go`、Rust inline tests、CMake test targets 和 `*.Tests` project。它只记录 Source/Test Mapping、命令、退出码、Evidence 和 waiver，不规定统一测试目录，也不定义测试方法论。

行为修改必须映射到本次更新的测试、有效替代验证或明确 `waived_by_user`。测试存在但未运行，不是通过证据。

### Review

普通小改动由实施者检查 Diff、相关测试和明显影响。

公共接口、协议、持久化格式、安全、权限、认证、并发、资源生命周期、数据迁移、大范围跨模块重构、发布或合并准备，以及用户明确要求时，强制独立 Review。

Review 意见必须先核对代码库事实，再接受、修改或反驳。`wuyong-codereview` 是按需实际 Reviewer 工具，不拥有完成权限。

## Delegation / Worktree

只并行无共享写状态、无路径冲突且依赖满足的 Work Unit。真实委派至少记录：

```yaml
work_unit_id:
owned_paths:
dependencies:
acceptance:
integration_owner:
assignment_id:
runtime_agent_id_or_spawn_call_id:
status:
result_reference:
```

无真实 Subagent 能力时默认降级为单 Agent 连续执行；只有用户明确把真实并行设为硬前提时才阻断。不得为凑 Agent 数拆任务，也不得把角色扮演、计划或 Worker 自报当作真实运行证据。

多 Agent 写入、大型高风险改动或脏工作区需要隔离时可使用 Runtime Foundation 的 Worktree Adapter。普通小任务、只读分析或宿主已隔离时使用当前工作区。Worker 不 commit、不 push。

## Tool / Permission Boundary

真实工具能力继续受 Path Boundary、Repository Scope、Credential、Production、付费服务、Git Write Authorization、Worktree、CLI-Anything Adapter、Publish Package、Human Ownership Gate 和 Runtime Observation Contract 控制。

诊断只能采集和报告证据，不得成为产品、构建、启动、存储或运行时准入门禁。

## Verification Gate

未运行能够证明 Acceptance 的实际验证，不得写完成。每项 Acceptance 必须映射到真实命令、完整退出码和可定位 Evidence；Build、Lint、Typecheck、Test 或其他必要验证任一失败时，不得写 pass。

Verification Gate 同时接收 `changed_files` 与 `change_scope_map`，并调用 `internal-runtime/scope-lock/` 做 Diff Scope Audit。必须满足：

```text
changed_files - mapped_files == empty
```

否则输出 `completion_decision: blocked`、`reason: unmapped_changed_files`。Changed File 缺少 Acceptance、命中 `no_touch`、属于未授权任务前 Dirty File、reason 不属于 `requested_change|required_support|test_for_requested_behavior`、存在未授权 Material Scope Expansion，或 Scope Guard 返回 `scope_expansion_required|out_of_scope|blocked` 时均不得 `pass`。

`allowed_paths` 或 Path Boundary 只回答“能不能访问”，不回答“该不该修改”；整个允许目录不能被视为任务范围。Path Boundary 与 Scope Lock 必须同时满足。

允许的结果：

```text
pass | partial | blocked | unverified | waived_by_user
```

`pass` 表示所有 Acceptance 均有真实通过证据；`partial` 表示只证明部分 Acceptance；`blocked` 表示权限、路径、环境或外部状态阻断；`unverified` 表示未运行或证据不足；`waived_by_user` 只标记用户明确豁免的范围，不等于验证通过。

Worker result、cache、计划、checklist、AI 自评或单独的 exit 0 都只是候选输入，不能替代 Acceptance-Evidence 映射。有 Diff 时做风险相称的影响检查；安全敏感 Diff 触发安全与负向测试审查。

## Final Reporting

默认只输出：

```text
结果
主要修改
验证结果
剩余风险（仅存在时）
范围外发现（仅存在且确有价值时）
```

必须列出实际修改文件、实际运行的验证命令及结果。未运行写 `unverified`；失败或阻断必须如实报告。只有存在范围外发现时才列出发现内容、未处理原因和是否建议另开任务；范围外发现不属于当前任务未完成工作。普通任务不输出冗长 Scope Contract。长任务约每 30 秒给出简短进度。

## 按需读取

- `references/risk-matrix.md`：风险、测试、Review、Worktree 判断需要展开时读取。
- `references/managed-workflow-trigger.md`：Managed Workflow、恢复或持久化边界需要展开时读取。
- `references/legacy-input-normalization.md`：遇到已移除入口或旧调用语法时读取。
- `internal-runtime/test-evidence/`：行为 Diff 需要测试映射和 Evidence Gate 时调用。
- `internal-runtime/scope-lock/`：所有写任务在写入前和有 Diff 的 Verification Gate 中调用。
- `internal-runtime/verification/`：需要稳定 Schema 或确定性验证判定时调用。
- `internal-modules/wuyong-runtime-foundation/`：需要真实 Worktree、委派、冲突或结果 Evidence 时调用。
- `../wuyong-workflow-runtime/`：仅 Managed Workflow 启用。

## 最低验证

```bash
python3 scripts/run_route_engine_selftest.py
python3 scripts/run_verification_gate_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/run_strong_model_wizard_residual_selftest.py
```
