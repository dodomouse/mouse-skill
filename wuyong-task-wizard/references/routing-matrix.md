# Routing Matrix

## 元数据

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
dominant_safe_option: auto_resolve
```

`public_menu_count: 0`，菜单状态为 `not_applicable_menu_removed`。用户直接描述任务，Wizard 通过 Instruction Analysis 记录 `selected_route_source`，不展示或要求选择内部 route。

`wuyong-task-resume` 是唯一公开的工程项目恢复 alias，而不是公开菜单或第二执行入口。
精确调用归一化为 `task-wizard+route_modifier=project-resume`；Alias 只读访问当前
`IMPLEMENTATION_ROOT` 与显式 `project_slug` 绑定的 canonical v4 snapshot，随后进入
Wizard resume/preflight。

## 路由模板

| route | 默认模式 | slice | 执行者 | 持久化 |
| --- | --- | --- | --- | --- |
| `healthcheck` | Direct Execution | `healthcheck-slice` | native strong model + real command evidence | 否 |
| `bugfix` | Direct Execution | `bugfix-slice` | native strong model diagnose/fix/verify | 否 |
| `code-analysis` | Direct Execution | `readonly-analysis-slice` | native strong model | 否 |
| `small-task` | Direct Execution | `vertical-slice` | native strong model implement/verify | 否 |
| `large-playdown` | Managed Workflow | `playdown-plan-slice` | native strong model + optional runtime tools | 是 |
| `takeover` | 按已有状态决定 | `takeover-readonly-slice` | native strong model + task context | 已有状态时 |
| `project-init` | Direct Execution | `project-init-slice` | native strong model + internal `wuyong-task-init` | 否 |

`project-resume` 是 `takeover`/resume 的公开只读 alias modifier，不新增独立 route
lifecycle。Alias 阶段不写 snapshot；新的 checkpoint 仍要求 fresh V9 managed route、
workflow admission、checkpoint driver receipt 和 revision/digest CAS。

这些是内部分类，不是公开菜单。普通任务不加载 Reference，不生成公开计划，不创建任务号、`codex_context`、`codex_artifact` 或 reviewer agent。

## Project Init

项目级初始化、刷新或检查请求按 Instruction Analysis 归一化为：

```yaml
route: project-init
internal_module: wuyong-task-init
task_init_action: initialize | refresh | validate
project_mode: existing-project | greenfield-project
```

`initialize` 区分已有工程与 greenfield；`refresh` 只刷新用户点名的项目画像、命令/验证
基线或已授权领域产物；`validate` 只读检查结构、引用、新鲜度和约束合同。旧
agent-friendly 新工程输入兼容归一化为 `project-init + greenfield-project`，不新增公开
入口或菜单。

以下请求不进入 `project-init`：普通 Bugfix、功能/测试/构建/文档修改、普通只读分析、
仅需要 Scope Lock、单独生成代码地图、单独维护业务知识。后两者分别按需加载
`wuyong-code-map` 与 `wuyong-business-map`；普通任务不加载 `wuyong-task-init`。

## 按需收尾与评审路由

重型收尾和独立评审能力不属于 Direct Execution 的默认加载集合：

| module | 唯一允许的加载路由 |
| --- | --- |
| `wuyong-closeout-sync` | `managed-workflow`、`resume`、`publish`、`explicit-knowledge-sync` |
| `wuyong-codereview` | `explicit-review`、`high-risk-review`、`publish` |

`healthcheck`、`bugfix`、`code-analysis` 和 `small-task` 不默认加载上述模块。旧内部
`closeout` 调用只作为 `publish` 的兼容别名，不恢复普通任务的形式化收尾。

## Direct Execution

```text
Instruction Analysis → 调查 → 修改 → 验证 → 报告
```

适用于只读分析、healthcheck、单 Bug、小功能、单模块或文档修改、测试补充和边界清楚的中等工作。

- `plan_visibility: internal-by-default`
- `plan_output_required: false`
- `required_route_skills: []`
- `runtime_artifacts: none`
- `default_user_confirmations: 0`
- `default_user_interactions: 0`
- `max_user_interactions_per_task: 10`
- 原始工程请求授权当前仓库内的常规读取、修改和本地验证。
- 先查工程事实；明显安全占优方案自动采用。只有必须由用户决定的业务结果、范围或高风险
  边界才询问，一次一个决策维度。

路由输出保留兼容字段 `default_user_confirmations` 和
`additional_user_confirmation_required`，并提供 `interaction_policy` 与
`decision_policy` 确定性元数据。路由引擎只报告明显风险信号，不仅凭关键词代替 Wizard
对代码、知识和任务上下文的判断，也不创建 Decision Session。交互计数与 Managed
Workflow `max_iterations` 完全分离。`count_source` 明确为
`default|decision_session|untrusted_hint`：未创建 Session 时 current=0；可信任务身份
命中 active Session 时读取真实计数；调用方整数不能冒充权威状态。

## Managed Workflow

仅在以下情况进入 Workflow Admission：

- 用户显式调用 workflow 或 bounded-loop modifier；
- 多阶段长任务或跨会话恢复；
- 多个真实、独立且需要协调的 Work Unit；
- 需要持久化 Evidence 或有界恢复。

Managed Workflow 在 admission 后才创建项目内状态和 evidence。普通任务不会因缺少 workflow runtime 而阻断。

## 执行决策

路由输出使用一个紧凑的 `execution_decision`：

```yaml
mode: direct | managed
isolation: current-workspace | worktree
delegation: single-agent | parallel-independent
testing: verify | regression | tdd | negative-case
review: self | independent
```

Worktree 只在用户已授权隔离且风险或并发确实需要时选择。只有用户当前指令显式要求创建新分支时才允许创建；Worktree、隔离、并发或风险判断都不能推导该授权。缺少显式指令时使用当前工作区或既有隔离环境，无法继续则直接 `block`，不得询问、暗示、建议或咨询创建新分支。

## 测试决策

| 变更 | 测试方式 |
| --- | --- |
| 稳定 Bug | regression；适合时先失败再修 |
| 协议、算法、状态机、兼容性 | tdd |
| 公共 API | contract + regression |
| 安全、认证、权限 | negative-case |
| 数据迁移 | 正向、边界、回滚 |
| 普通业务逻辑 | behavior |
| UI 视觉 | render、E2E 或人工验收 |
| 配置 | build、启动或解析 |
| 硬件集成 | integration smoke、HIL 或测量证据 |
| 文档 | 格式、链接或构建 |

Test Evidence 工具发现并复用项目原生测试结构，记录 Source/Test Mapping、验证命令、完整输出、退出码和 Evidence。没有测试证据时只能记录明确范围的 `waived_by_user`，不能伪装为 verified。

## Review 决策

普通小改动由实施者检查 Diff、相关测试和明显影响。以下情况使用独立 Review：

- 公共接口、协议、持久化格式；
- 安全、权限、认证；
- 并发、资源生命周期；
- 数据迁移；
- 大范围跨模块重构；
- 发布或合并准备；
- 用户明确要求。

Review 意见必须先核对代码库事实，再接受、修改或反驳。Reviewer 结果不替代 Verification Gate。
全局系统风险 Review 与 Task / Scope Compliance Review 各自输出结论；前者通过不能
掩盖 Acceptance 缺失、实现偏离、未请求行为、无映射 Changed File 或
语义 `out_of_scope` 变更。正式 bundle 绑定固定真实 Diff 与同一 Verification/
Scope/task diff；普通低风险任务轻量自检，高风险和发布准备使用 fresh-minimal 独立
上下文，缺合同或证据返回 `INCONCLUSIVE`。

## Delegation

只有已物化、无共享写状态且无路径冲突的 Work Unit 才能并行。每次真实委派需要：

```yaml
work_unit_id:
owned_paths:
dependencies:
acceptance:
assignment_id:
runtime_agent_id_or_spawn_call_id:
status:
result_reference:
```

宿主没有真实 subagent 能力时自动降级为 `single-agent` 连续执行。只有用户明确把“真实并行”设为硬前提时才 `block`。Worker 不 Commit、不 Push，Worker 自报完成也不是验证证据。

## Legacy Normalization

“使用 Superpowers”及旧 `superpowers:*` 输入只做兼容归一化：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
```

用户提示：`Superpowers 支持已移除，本任务使用 Wizard 内建的严格工程规则执行。`

## Authorization

- 当前仓库内普通工程读写和验证由用户原始工程请求授权。
- commit、push、publish 仅由用户原始指令授权，不重复确认对应动作。
- 创建 PR 与 force push 永久禁止；相关请求直接 `block`，不得转化为创建分支问题。
- 新分支仅在用户当前指令显式要求创建时允许；否则禁止创建，也禁止在任何问题、选项、建议或提示中明示、暗示、咨询创建或命名新分支。
- 仓库外写入、生产、凭据、系统配置、不可逆迁移、付费服务进入 `needs_user_decision|block`。

## Verification Gate

未实际运行能够证明 Acceptance 的命令、未检查完整输出和退出码，不得声称完成。结果只能是：

```text
pass | partial | blocked | unverified | waived_by_user
```

Acceptance 必须映射到真实 Evidence；测试通过但 Build 失败不能是 `pass`。
