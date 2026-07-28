# wuyong-task-wizard

## 定位

`wuyong-task-wizard` 是 Wuyong Skill Cluster 的唯一公开任务入口。用户直接描述任务；Wizard 由原生强 Agent 编码模型连续执行，不显示固定菜单，也不要求用户记住内部 module。
`wuyong-task-resume` 是唯一公开的工程项目恢复 alias，不是第二个执行入口；它只读加载
当前工程的 canonical v4 snapshot，然后回到 Wizard preflight。

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
$wuyong-task-resume [<task_id>]
```

用户只提供可选的 `task_id`。宿主从当前工程推导 `implementation_root` 与
`project_slug`，再将它们作为内部 wrapper 参数传入；这两个参数不属于公开调用语法。

已有六位任务编号时，`$wuyong-task-wizard 123456` 进入 resume/preflight。`-s|--supervisor` 只保留解析兼容，返回 `blocked-control-plane-removed`，不会恢复旧控制面。
项目本地 Managed snapshot 恢复使用 `$wuyong-task-resume`；它归一化为
`task-wizard+route_modifier=project-resume`，不替代 Codex 原生 `/resume`，也不能直接
保存 snapshot。

## 强模型基线

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

弱模型可按 best-effort 读取合同，但不得因为能力不足而增加固定菜单、阶段审批、冗长计划或无证据完成声明。
本 Skill 不安装、不调用、不探测也不依赖外部工程方法 Skill；GPT-5.6 Sol+ 的原生工程
能力是默认执行者，确定性 Runtime 只负责权限、范围、状态和 Evidence。

## Wizard 的六项职责

Wizard 只承担：

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

技术分析、内部计划、实现、调试、测试和普通自审由原生模型直接完成，不构成 Wizard 的第七项职责。只有通过 Optional Runtime Admission 后，runtime tools 才能物化、拆分和调度 work unit。

## 授权边界

用户使用“修改、修复、实现、开发、重构、优化、更新、删除冗余代码、补充测试、改造”等工程动词时，只授权当前目标仓库内完成明确目标所不可缺少的最小读取、写入、必要代码或测试创建和本地验证。相邻问题、未请求清理/格式化/重构、依赖/构建/CI/文档/发布调整、未来扩展抽象和无法映射到当前 Acceptance 的修改不在授权内。

以下边界仍需 `needs_user_decision|block`：

- 不同选择会产生不同业务结果，且缺少必要业务规则；
- 目标仓库或范围无法确定，或需求互相冲突且无法技术裁决；
- 仓库外写入、系统配置、credential 或 secret；
- 生产操作、不可逆迁移或大规模用户数据删除；
- 付费服务或明显外部成本；
- 未授权的 commit、push、publish 或明显超范围破坏性修改；
- force push 或创建 PR，始终阻断。

用户原始请求已明确 commit、push 或 publish 时，该指令就是对应动作的授权；发布前仍需通过 Verification、Human Ownership 和 allowed-path package review。创建 PR 永久禁止。只有用户当前指令显式要求创建新分支时才允许创建；其他指令均不得推导该授权，且所有问题、选项、建议和提示都不得明示、暗示或咨询创建、命名新分支。缺少显式指令时继续使用当前分支，无法继续则直接报告 `blocked`。

## Direct Execution

只读分析、healthcheck、单 bug、小功能、单模块、文档、测试和依赖清楚的中等任务默认直接执行：

```text
调查 → 修改 → 验证 → 报告
```

Direct Execution 的固定默认值为：

```yaml
visible_or_persisted_plan: none
routine_user_confirmations: 0
default_user_interactions: 0
max_user_interactions_per_task: 10
runtime_artifacts: none
task_number: none
delegation: single-agent
```

因此普通任务不进入 Managed Workflow，不创建 `codex_context`、`codex_artifact`、Closeout Sync Report 或 final output copy，不逐阶段询问是否继续，也不启动独立 Reviewer Agent。模型可在内部完成必要推理与技术取舍；只有用户明确要求计划、任务跨越高风险边界，或确需真实并行 ownership / 跨会话恢复时，才离开上述默认值。

提问前先查工程事实；普通技术选择和安全、可逆、不扩围的明显占优方案由模型决定。只有
不同答案实质改变业务结果、目标、Acceptance、范围或外部/不可逆风险，且工程无可靠答案
和安全默认项时，才一次询问一个决策维度。Decision Gate 在首次确需提问时于仓库外懒
加载，按宿主签发任务身份和仓库身份找回唯一 Session 并去重；漏传 Session ID 或换目录
不能重置，第 11 次问题返回 `user_interaction_limit_reached`。用户交互次数不复用
Managed Workflow `max_iterations`，调用方整数仅是非权威提示。

所有写任务仍使用轻量 Scope Lock：第一次写入前从真实 Git 状态创建仓库外临时 Session，
预期文件外首次写入执行 `authorize-path`；Material Expansion 经用户批准后必须通过
`authorize-expansion` 原子记录到既有 Session，不能预加载伪授权。最终从实际 Git 与
非 volatile ignored 文件状态计算 Changed Files 和完整任务 Diff 指纹。调用者漏报不能
绕过 Guard，普通源码不能仅凭 `required_support` 自动扩展。Direct Execution 不生成
任务号、Artifact、Worktree 或完整 Slice Contract。

初始具体路径或递归写入根中任务前已存在的 ignored 文件仍默认按 Dirty File 阻断；
只有用户用 `authorize-dirty-waiver` 接受当前完整内容并形成 baseline/current 指纹绑定
回执后才能继续。该窄例外不适用于 tracked/untracked、范围外或 `no_touch` 文件，且不
跳过 Changed Files、Acceptance、预算或最终 Diff 审计。ignored 分类只来自 live
Session baseline；Verification Gate 通过 same-process capability 绑定分类、回执和
当前指纹，stateless payload 不能自报放行。

Scope Contract 可选记录 `primary_output`、`in_scope`、`out_of_scope`、`constraints`、
`assumptions` 和 `resolved_decisions`，并绑定同一摘要。v2 的 in/out 是业务语义，
文件范围由 expected paths/roots/no_touch 独立管理；可信 Decision receipt 仅可在首次
产品写入前更新原 Session，写入后合同冻结。

## 内部项目初始化

项目级 Agent 开发资料的初始化、刷新和检查仍从 `$wuyong-task-wizard <task>` 进入。
Wizard 仅在用户明确提出这类目标时加载内部 `wuyong-task-init` Module：

```yaml
route: project-init
task_init_action: initialize | refresh | validate
public_discoverable: false
```

- `initialize` 为已有或新建工程生成五个项目级配置：项目画像、scope policy、命令目录、
  验证配置和 init manifest。
- `refresh` 按已授权目标刷新项目画像、代码地图、业务知识、命令目录、验证配置或
  freshness 记录。
- `validate` 只读检查产物结构、引用、新鲜度、范围建议、命令和验证配置。

代码地图继续使用 `wuyong-code-map`，业务知识继续使用 `wuyong-business-map`；
`wuyong-task-init` 只是编排者。项目目录、`.code-map/**`、业务知识根与 `AGENTS.md`
受管理区域分别需要写入授权，生成的 policy 或候选不授予当前或未来写权限。该路径不修改
产品源码，不自动安装依赖、初始化 Git、创建分支、commit、push、PR 或发布；公开 Skill
数量仍为 8，唯一公开任务入口仍是 Wizard。
项目画像只引用已有统一术语与重要决策入口：`role/authoritySource` 区分 Business Map
projection、用户维护的 authoritative input 与 proposal，决策
记录仅用于改变成本高、背景难理解且存在真实方案取舍的事项。不创建空术语/ADR 文件，
也不增加第六个强制初始化产物。

## Optional Runtime Admission

只有以下情况进入 Managed Workflow：

- 用户显式调用 `$wuyong-workflow-runtime` 或 `$wuyong-loop-task`；
- 跨会话 resume、takeover 或持久化恢复；
- 多阶段长任务需要状态、Evidence 或有界恢复；
- 存在多个依赖满足、无共享写状态且路径不冲突的独立 work unit。

Managed Workflow 才按需创建：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`wuyong-task-resume` 的 alias 读取阶段保持零写。它返回 snapshot 的 revision/digest 后，
Wizard preflight 仍须重新检查 workspace drift、Scope/Policy/Path 与 managed admission；
只有 checkpoint driver 可执行 exclusive create 或 bound CAS。

work unit 由 runtime tools 在准入后物化，并至少绑定 `work_unit_id`、`owned_paths`、`dependencies`、`acceptance`、`integration_owner`、`assignment_id` 和真实 runtime identity。不得为凑 Agent 数拆任务。

宿主具备真实 subagent 能力时，只并发派发相互独立的 work unit；无真实能力时默认回退单 Agent 连续执行。只有用户把真实并行设为硬前提时，能力缺失才阻断。Worker 不 commit、不 push，角色扮演、计划和 Worker 自报都不能冒充运行证据。

大任务切片从入口贯通到可独立演示或验证的结果，并记录 `blocked_by`、
`demo_or_verify`、`business_value` 和 `integration_owner`；依赖未完成时不得执行。
普通小任务不加载完整切片协议，也不要求用户逐片批准。机械迁移采用
`expand → migrate in bounded batches → contract`。

## 原生测试发现

Test Evidence 工具发现并复用项目原生测试结构和 runner，包括但不限于：

- `tests/`、`test/`；
- `src/test/java/`、`src/test/kotlin/`；
- `*.spec.ts`、`*.test.ts`、`*_test.go`；
- Rust inline tests、CMake test targets；
- `*.Tests` project 及项目配置声明的测试入口。

它只记录 Source/Test Mapping、命令、完整退出码、Evidence 和 waiver，不规定统一测试目录，也不定义测试方法论。行为修改必须映射到本次更新的测试、有效替代验证或明确 `waived_by_user`；测试存在但未运行不构成通过证据。

测试方式按变更选择：稳定 bug 需要回归用例；协议、算法和状态机适合 TDD；安全、认证和权限需要 Negative Case；UI、配置、硬件与文档使用各自可证明行为的原生验证。

## 独立 Review

普通小改动由实施者检查 diff、相关测试和明显影响。仅以下高风险或显式场景强制独立 Review：

- 公共接口、协议或持久化格式；
- 安全、权限或认证；
- 并发或资源生命周期；
- 数据迁移；
- 大范围跨模块重构；
- 发布或合并准备；
- 用户明确要求。

Review 意见必须先核对代码库事实。`wuyong-codereview` 是按需 Reviewer 工具，不拥有完成权限。

全局系统风险 Review 与 Task / Scope Compliance Review 独立结论。后者核对
Acceptance、原始目标、未请求行为/重构/依赖/配置、Changed File 映射、同文件内夹带
修改与语义 `out_of_scope`。正式 bundle 将 hunk 绑定固定真实 Diff、Acceptance 绑定同一
Verification/Scope/task diff；任一方向失败都阻断最终通过，证据不足写 `INCONCLUSIVE`。

## Verification Gate

未运行能够证明 Acceptance 的实际验证，不得声称完成。每项 Acceptance 必须映射到真实命令、完整退出码和可定位 Evidence；Build、Lint、Typecheck、Test 或其他必要验证任一失败时，不得写 `pass`。

允许的结果：

```text
pass | partial | blocked | unverified | waived_by_user
```

Worker result、cache、计划、checklist、AI 自评或孤立的 `exit 0` 都只是候选输入，不能替代 Acceptance–Evidence 映射。有 diff 时执行风险相称的影响检查；安全敏感 diff 触发安全与负向测试审查。

Verification 命令前后都执行真实 Diff Audit，并比较 `task_diff_sha256`。即使 Changed
File 集合不变，只要验证命令继续改写同一文件也必须阻断。`actual_changed_files` 与 Claim
不一致、未映射、目录级 `no_touch`、未授权 Dirty Patch、非法 reason/authorization
source、未授权 Material Expansion 或验证命令生成的新 Diff 时均为 `blocked`。
`allowed_paths` 不等于 Task In Scope。

## Final Reporting

普通任务默认只输出：

```text
结果
主要修改
验证结果
剩余风险（仅存在时）
范围外发现（仅存在且确有价值时）
```

必须列出实际修改文件、实际运行的验证命令及结果。未运行写 `unverified`；失败或阻断必须如实报告。长任务约每 30 秒输出简短进度。

## 最低验证

```bash
python3 scripts/run_route_engine_selftest.py
python3 scripts/run_decision_gate_selftest.py
python3 scripts/run_task_compliance_review_selftest.py
python3 scripts/run_verification_gate_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/run_strong_model_wizard_residual_selftest.py
```
