---
name: wuyong-task-wizard
description: 唯一公开任务执行入口：面向强 Agent 编码模型执行指令分析、风险授权、按需运行时准入、验证门禁与结果报告。
---

# wuyong-task-wizard

`wuyong-task-wizard` 是 Wuyong Skill Cluster 的唯一公开任务入口和任务执行入口。用户直接描述任务，Wizard 默认由原生强 Agent 编码模型连续执行；所有用户可见输出默认使用简体中文。

`wuyong-task-resume` 是唯一公开的工程项目恢复 alias，不是第二个任务执行入口。它只从显式 `project_slug` namespace 读取 canonical v4 snapshot，再归一化进入本 Wizard。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
startup_references_loaded: 0
default_runtime_artifacts: none
default_user_confirmations: 0
default_user_interactions: 0
max_user_interactions_per_task: 10
plan_visibility: internal-by-default
completion_authority: verification-gate
```

本 Skill 直接为 GPT-5.6 Sol 及更强后继模型优化，不依赖外部工程方法 Skill；不得为了弱模型兼容恢复固定菜单、微步骤 Skill、强制阶段审批、角色式 review 或外部 provider。

## 唯一职责

Wizard 只承担六项职责：Instruction Analysis、Risk Classification、Authorization Boundary、Optional Runtime Admission、Verification Gate、Final Reporting。

模型能直接完成的技术工作不建立独立 Skill；确定性实现按需放入 `internal-runtime/`、`wuyong-runtime-foundation` 或 `wuyong-workflow-runtime`。

## Instruction Analysis

解析目标、仓库、范围、交付物、读写意图、显式 modifier、验收标准和高风险边界。多个合理技术方案不等于需要询问；模型应选择合适方案，并在结果中说明关键取舍。

下列工程动词只授权当前目标仓库内完成目标所必需的最小读写、测试和本地验证：

```text
修改|修复|实现|开发|重构|优化|更新|删除冗余代码|补充测试|改造
```

该授权不包括相邻问题、未请求的清理/重构、依赖/构建/CI/文档/发布调整或无法映射 Acceptance 的修改；所有写入必须通过 Scope Lock，且不自动扩展到仓库外、凭据、生产、不可逆迁移、付费服务、Git 写入或 publish。force push 始终禁止，创建 PR 永久禁止。

### 关键决策协议

普通任务默认用户交互次数为 0，单任务硬上限为 10。询问前先查代码、测试、配置、文档、历史、地图、知识和运行证据；只有答案无法可靠查得、不同答案实质改变业务结果/目标/Acceptance/范围/不可逆风险或外部授权、没有安全占优默认项、模型不能按工程约定决定，且不回答很可能做错或必须停止风险操作时，才可提出一个阻断性问题。
明显占优、可逆、兼容且不扩围的方案直接采用；普通技术选择不得提问。每次只问一个决策维度并给出背景与推荐；推荐仍改变业务、范围或风险时说明为何不能自动采用。
第一次确需询问时才在仓库外懒加载 `internal-runtime/decision-gate/`；宿主签发的 `task_interaction_id` 与仓库身份绑定唯一 active Session，漏传 Session ID、换 `session_root` 或调用方整数都不能重置/冒充计数。问题须绑定事实检查、证据不足、用户专属决定、选项影响和推荐项不能自动采用的原因；不存敏感原文，同 `dedupe_key` 复用，第 10 次允许，第 11 次返回 `blocked/user_interaction_limit_reached`。交互计数与 Managed Workflow `max_iterations` 完全分离。
新分支是不可询问红线：任何问题、选项、推荐或提示都不得明示、暗示、建议、咨询创建或命名新分支。只有用户当前指令显式要求创建新分支时才允许创建；否则继续使用当前分支，无法继续则直接报告 `blocked`，不得询问用户是否需要创建。创建 PR 永久禁止，用户要求创建 PR 时直接报告 `blocked`，不得转化为分支问题或其他 PR 流程。
旧输入“使用 Superpowers 完成任务”只做兼容归一化：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
notice: Superpowers 支持已移除，本任务使用 Wizard 内建的严格工程规则执行。
```

显式 `$wuyong-task-resume [<task_id>]` 只做恢复 alias 归一化。宿主从当前工程推导 `implementation_root` 与 `project_slug`，并仅将它们作为内部 wrapper 参数传入：

```yaml
requested_skill: wuyong-task-resume
normalized_to: task-wizard+route_modifier=project-resume
alias_access: read-only
public_execution_entry: wuyong-task-wizard
```
## Scope Lock / 禁止支线任务

Scope Lock 在 Instruction Analysis 后、Execution Decision 前始终生效：

```text
读取可以扩大到理解问题所需的范围；
写入只能覆盖用户明确要求的结果，以及没有它就无法完成该结果的最小必要修改。
```

读取权限、Path Allowed 和目录访问权都不等于 Task In Scope。每个 Changed File 必须由 `change_scope_map` 映射当前 Acceptance；相邻问题、旧失败和技术债只报告。

### 真实 Git 基线与临时 Session

第一次写入前必须调用 `internal-runtime/scope-lock/scope_guard.py create-session`。它以无 Shell 拼接的 Git argv 和 `-z` 输出记录仓库根、HEAD、staged、unstaged、untracked、rename/delete、任务前 Dirty File 与 Patch 指纹，并绑定随机 `scope_session_id`。

完整 `scope_lock`、`change_budget` 字段与 CLI 合同见 `internal-runtime/scope-lock/README.md`，不得在调用侧另建宽松 schema。

合同路径必须是仓库相对 POSIX 路径；拒绝绝对路径、`..` 和未规范化路径，大小写按实际平台判断，目录级 `no_touch` 阻止全部子路径。Direct Session 只在内存或仓库外临时目录。

轻量 Scope Contract 向后兼容记录 `primary_output|in_scope|out_of_scope|constraints|assumptions|resolved_decisions`，并与 goal/Acceptance 一起进入 `scope_contract_sha256`；v2 的 in/out 是业务语义，文件范围独立由 expected paths/roots/no_touch 管理。可信 Decision receipt 仅可在首次产品写入前更新既有 Session；写入后合同冻结，不能新建 Session 或事后补授权绕过，Direct 不因此生成正式规格。

### 写入前授权

`expected_write_paths` 是具体文件集合。修改集合外文件前调用 `authorize-path`；目标已变化时拒绝补授权。只有确定性测试伴随文件、真实 rename pair 和工具证明的授权伴随文件可自动加入。其他生产、接口、配置、新模块或跨域文件必须先取得最小 Material Expansion 授权，再由 `authorize-expansion` 将授权与路径绑定。禁止预加载 expansion 或新建 Session 冒充授权。

`expected_write_roots` 只有显式 `recursive=true` 才生效，是后代的初始写授权和持续监控根；后代无需逐文件 `authorize-path`，但仍须映射 Acceptance 并进入实际 Diff。`no_touch` 优先，递归根不得扩大仓库外、发布或其他风险授权。

Scope Map reason 只允许 `requested_change|required_support|test_for_requested_behavior`；authorization source 只允许 `explicit_user_scope|initial_scope_lock|deterministic_test_companion|authorized_scope_expansion`。`required_support` 必须有可验证 `causal_evidence`，模型文本或最佳实践不是授权。

任务前 Dirty File 默认阻断；只有它是用户明确目标、必须修改、保存基线 Patch Hash、最终确定性证明原 Patch 保留且未整文件 restore/checkout/覆盖时才可授权，否则 `needs_user_decision`。禁止 `git reset --hard` 和自动 restore/checkout。
用户明确接受当前完整内容为权威版本后可调用 `authorize-dirty-waiver`，精确绑定 file、Acceptance、授权 reference 和固定 decision。Receipt 绑定 baseline/current fingerprint；被 waiver 文件再变化即失效，其他文件仍独立审计。该路径报告 `waived_by_user`，不得写 `pass`。
若 live Session baseline 将文件确定为 `ignored`，且文件属于初始具体路径或递归 `expected_write_roots`，上述精确回执可补足未预列 `authorized_dirty_files` 的授权；无回执时仍按未授权 Dirty File 阻断。stateless payload 自报 ignored 分类无效，Verification 只接受 same-process live audit capability 绑定的分类/回执；该例外不适用于 tracked/untracked、范围外或 `no_touch` 文件，也不跳过 Changed File、Acceptance、预算和最终 Diff 审计。
### 实际 Diff 与预算

最终 `audit-diff` 从真实 Git 计算 `actual_changed_files` 并精确比较 claim，漏报/虚报返回 `changed_file_claim_mismatch`。Guard 只用 actual diff 判 Scope；expected files/module roots/count 必须实际执行，文件数不能单独决定越界。
初始 `expected_write_paths` 和递归 roots 后代属于初始范围，不因不在业务 `expected_module_roots` 下占用 unexpected module budget；模块预算只约束未被初始目标覆盖的意外扩张。

Git Scope 还审计被 `.gitignore` 排除但不属于明确 cache/build volatile roots 的文件；普通 ignored 配置、源码或新文件不能绕过 Changed File 审计。被强制监控的初始范围 ignored 产物也不自动放行，只能由内容绑定的用户 waiver 精确授权；未被强制监控的缓存/依赖/构建输出仅作为噪声排除，不获得写授权。

Scope Guard 只确定性审计路径、Git/文件状态、授权与 Diff，不替代逐 hunk 语义判断。
已授权文件内的顺手清理仍是扩围；无原生写拦截时不得伪称 sandbox，越界写入必须阻断。

非 Git 项目返回 `scope_baseline_status: unavailable`；有写入且宿主不能提供可信变化列表时最多 `unverified`。范围外发现不询问、不实施，只在确有价值时报告。

## Execution Decision

每个任务只需在内部确定 direct/managed、current-workspace/worktree、
single-agent/parallel-independent、测试方式与 self/independent review。

### Direct Execution

普通只读分析、healthcheck、单 bug、小功能、单模块、文档、测试和依赖清楚的中等任务默认：

```text
调查 → 修改 → 验证 → 报告
```

Direct Execution 默认不输出或保存计划，不创建任务号、`codex_context`、`codex_artifact` 或 Worktree，不进入 Managed Workflow，不启动 Reviewer Agent，不询问是否继续，也不逐阶段重复解释。

### 内部 `project-init` 编排

用户明确要求为已有或新建工程初始化、刷新或检查项目级 Agent 开发资料时，Wizard 内部归一化为 `route=project-init`、`internal_module=wuyong-task-init`、`task_init_action=initialize|refresh|validate`。
`initialize` 建立项目画像、scope policy、命令目录、验证配置和 freshness manifest；`refresh` 按授权目标刷新项目画像、代码地图、业务知识、命令或验证配置；`validate` 只读检查结构、引用、新鲜度、范围建议、命令目录、验证配置和 Agent 说明。
普通 Bug、功能、测试、构建、只读分析、单独代码地图或单独业务知识请求不加载该 Module。它只组合 `wuyong-code-map` 与 `wuyong-business-map` 的既有合同，不复制其格式或取得其写入权限。
项目配置、`.code-map/**`、业务知识根和 `AGENTS.md` 受管理区域的授权彼此独立；任何项目画像、scope policy、地图或知识候选都不授予当前或未来任务写权限。
该 Module 不修改产品源码，不自动安装依赖、`git init`、创建分支、commit、push、PR 或发布；它不是公开 Skill、菜单项或 Wizard 的第七项职责。
项目画像可引用既有统一术语和重要决策入口；`role/authoritySource` 区分 Business Map projection、用户维护的 authoritative input、proposal 与 none，不成平行事实源。只有改变成本高、背景难理解且有真实方案取舍时才建议记录；不创建空 `CONTEXT.md`/ADR，不增加第六个强制文件。

### 何时显示简短计划

只在用户明确要求、跨仓库或多模块边界复杂、存在高风险步骤、需要真实并行 Ownership、
需要跨会话恢复，或长任务确需方向披露时，显示 goal、approach、affected areas、
verification 和 risks。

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
`project-resume` alias 的读取阶段不产生 runtime artifact；只有恢复载荷回到 Wizard
preflight 后，新的 V9 managed route/admission 与 checkpoint driver 才能按既有规则申请
exclusive create 或 bound CAS。恢复得到的 revision/digest 本身不是写授权。

## Risk / Authorization

普通 repo-scoped 工程请求可隐式允许。只有以下情况询问或阻断：

- 不同选择对应不同业务结果，且缺少必要业务规则；
- 目标仓库或范围无法确定，或需求互相冲突且无法技术裁决；
- 仓库外写入、系统配置、凭据或 secret；
- 生产操作、不可逆数据变化或大规模用户数据删除；
- 付费服务或明显外部成本；
- 未授权的 Git 写入、发布或明显超范围破坏性操作。

用户明确要求 commit、push 或 publish 时，原始指令就是对应授权，但仍需通过发布与 Human Ownership Gate。force push 和创建 PR 始终禁止。

对目标仓库执行 commit 时，默认写入该仓库的当前分支并服从其分支政策；不得把 Mouse Skill 源仓库的 `main-only` 规则传播为通用策略。只有用户当前指令显式要求创建新分支时才允许创建；commit、push、publish、隔离、Worktree、Workflow、PR 或工具建议都不构成该授权。未获显式指令时不得创建，也不得以明示、暗示、建议、咨询或询问命名等方式推动创建新分支；需要新分支才能继续时直接 `blocked`。Wizard 在任何情况下都不创建 PR。

## 原生工程规则

### Bugfix

稳定复现或建立可信失败信号，收集证据并定位最可能根因；每次只验证一个主要假设，做最小安全修复并补回归测试或有效替代验证。连续三次同类修复失败后停止叠加补丁，重新评估架构、环境或前提。

### Test

稳定 Bug 用回归测试；协议、算法、状态机适合时用 TDD；公共 API 与兼容性用契约和回归
测试；安全、认证和权限用 Negative Case；迁移覆盖正向、边界与回滚；普通业务逻辑用
行为测试；UI 用 Render/E2E/人工验收；配置用 Build/启动/解析；硬件用 Integration
Smoke/HIL/测量证据；文档检查格式、链接或构建。

Test Evidence 工具发现并复用项目原生结构，包括 `tests/`、`test/`、`src/test/java/`、`src/test/kotlin/`、`*.spec.ts`、`*.test.ts`、`*_test.go`、Rust inline tests、CMake test targets 和 `*.Tests` project。它只记录 Source/Test Mapping、命令、退出码、Evidence 和 waiver，不规定统一测试目录，也不定义测试方法论。

行为修改必须映射到本次更新的测试、有效替代验证或明确 `waived_by_user`。测试存在但未运行，不是通过证据。

### Review

普通小改动由实施者检查 Diff、相关测试和明显影响。

公共接口、协议、持久化格式、安全、权限、认证、并发、资源生命周期、数据迁移、大范围跨模块重构、发布或合并准备，以及用户明确要求时，强制独立 Review。

Review 意见必须先核对代码库事实，再接受、修改或反驳。`wuyong-codereview` 是按需实际 Reviewer 工具，不拥有完成权限。

全局系统风险与 Task / Scope Compliance Review 独立判定；正式 review bundle 固定真实 Diff，把 Acceptance 绑定同一 Scope/Verification/task diff，把 semantic hunk 绑定前后 fingerprint 与内容 hash，并核对语义 out_of_scope 和独立路径审计。低风险由实施者轻检，高风险/发布/用户要求用 fresh-minimal；任一失败不可掩盖，证据不足为 `INCONCLUSIVE`，范围外只报告。

## 大任务纵向切片

仅 Managed Workflow 或真正大任务加载完整切片。每片从入口贯通到可独立演示/验证结果，记录 `blocked_by|demo_or_verify|business_value|integration_owner`，依赖未完成不得执行；不简单横切或逐片求批。机械迁移用 `expand → bounded batches → contract`，每批可验证。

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

多 Agent 写入、大型高风险改动或脏工作区需要隔离时可使用 Runtime Foundation 的 Worktree Adapter，但 Worktree 不得绕过新分支红线；没有用户当前显式创建指令时只能使用当前工作区或既有隔离环境。Worker 不 commit、不 push。

## Tool / Permission Boundary

真实工具能力继续受 Path Boundary、Repository Scope、Credential、Production、付费服务、Git Write Authorization、Worktree、CLI-Anything Adapter、Publish Package、Human Ownership Gate 和 Runtime Observation Contract 控制。

诊断只能采集和报告证据，不得成为产品、构建、启动、存储或运行时准入门禁。

## Verification Gate

未运行能够证明 Acceptance 的实际验证，不得写完成。每项 Acceptance 必须映射到真实命令、
完整退出码和 Evidence。Verification Context
Hash 必须绑定 `scope_session_id`、基线 HEAD、actual/claimed Changed Files、
`task_diff_sha256`、Scope Map、expected paths、`no_touch`、授权 Dirty Files、
Material Expansion receipts、path authorizations 和仓库大小写语义。

运行验证命令前先执行真实 `audit-diff`；非 `in_scope` 时不运行昂贵 Full Test。命令结束
后重新读取 Git Diff，并比较绑定文件状态的 `task_diff_sha256`，防止格式化、代码生成、
Lock File、Snapshot、测试输出或同一个已授权文件的二次改写。前后完整任务 Diff 指纹
不一致时返回 `completion_decision: blocked`、
`reason: verification_command_modified_scope`。Changed File claim 不一致返回
`changed_file_claim_mismatch`；未映射文件、`no_touch`、未授权 Dirty File、非法 reason/
authorization source、未授权 Material Expansion 同样不得 `pass`。

Verification 只信任同一 Scope Session 的命令前后 live audit receipts，拒绝调用者预载
或拼装 path、Material Expansion、Dirty waiver 回执；文件、Acceptance、授权引用或
fingerprint 不匹配即 fail closed。Receipt 的 task Diff 只作 provenance，当前 Diff 仍独立审计。

允许结果是 `pass|partial|blocked|unverified|waived_by_user`。Path Boundary 只回答能否
访问，Scope Lock 回答是否应该修改，两者必须同时通过。Worker、cache、计划、checklist、
AI 自评或单独 exit 0 不能替代 Acceptance-Evidence 映射。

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
- `internal-runtime/decision-gate/`：只有首次确需关键用户决定时懒加载。
- `internal-runtime/scope-lock/`：所有写任务在写入前和有 Diff 的 Verification Gate 中调用。
- `internal-runtime/verification/`：需要稳定 Schema 或确定性验证判定时调用。
- `internal-modules/wuyong-runtime-foundation/`：需要真实 Worktree、委派、冲突或结果 Evidence 时调用。
- `../wuyong-workflow-runtime/`：仅 Managed Workflow 启用。

## 最低验证

```bash
python3 scripts/run_route_engine_selftest.py
python3 scripts/run_decision_gate_selftest.py
python3 scripts/run_task_compliance_review_selftest.py
python3 scripts/run_verification_gate_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/run_strong_model_wizard_residual_selftest.py
```
