# Internal Capability Coverage

## 启动边界

`wuyong-task-wizard` 是唯一公开任务入口。公开恢复 alias 与 modifiers 只提供显式信号，
不创建独立生命周期：

- `wuyong-task-resume`：唯一公开的工程项目恢复 alias，只读加载当前工程 snapshot 并回到 Wizard preflight；
- `wuyong-workflow-runtime`：Managed Workflow；
- `wuyong-loop-task`：bounded recovery；
- `wuyong-habit-ultra`：显式高并发偏好。

Direct Execution 启动时：

```yaml
startup_references_loaded: 0
required_route_skills: []
default_runtime_artifacts: none
default_user_confirmations: 0
default_user_interactions: 0
max_user_interactions_per_task: 10
plan_output_required: false
```

## Wizard 内建规则

下列规则直接属于 Wizard，不再通过认知型 Module 加载：

- Bug 先建立可信失败信号、定位根因，再做最小安全修复；
- 协议、算法、状态机、兼容性和稳定缺陷优先 TDD；
- 高风险 Diff 独立 Review，普通小改动自审；
- Review 意见先验证代码库事实；
- 只有独立、无路径冲突的 Work Unit 才并行；
- 不自动 Commit、Push、Merge、Delete 或 Force Push；
- 没有实际验证证据不得声称完成。
- 先查工程事实；明显安全占优方案自动采用，只有真正的业务/范围/高风险决定才询问；
- 用户交互硬上限 10，与 Managed Workflow `max_iterations` 完全分离；

这些规则不会触发计划文档、阶段批准、每任务一个 Agent 或形式化双 Review。

## Runtime Foundation

`wuyong-runtime-foundation` 是按需基础设施，不是方法论入口。它提供：

- Verification Evidence 执行与记录；
- feature-gated Worktree Adapter；
- Real Delegation 与冲突检测；
- Agent Result Evidence；
- 固定 runner primitives。

Raw evidence 只写入获准的 `ARTIFACT_ROOT`。缓存、Worker 结果和 AI 自评均不是完成证据。

## Test Evidence

Wizard 内部 Test Evidence 工具只负责：

- 发现项目原生测试结构；
- 记录 Source/Test Mapping；
- 记录验证命令、完整输出、退出码与 Evidence；
- 检查行为改动是否缺少测试或 `waived_by_user`。

支持的原生结构包括：

```text
tests/
test/
src/test/java/
src/test/kotlin/
*.spec.ts
*.test.ts
*_test.go
Rust inline tests
CMake test targets
*.Tests project
```

工具不得强制创建统一测试目录，也不得定义另一套 TDD 方法论。

## Decision Gate

`internal-runtime/decision-gate/` 是轻量确定性 runtime，不是公开 Skill 或第 31 个内部
Module。普通任务无关键问题时不创建 Session；第一次确需询问时才在仓库外临时目录记录
脱敏的必要摘要、`dedupe_key` 和交互计数，并绑定宿主签发任务身份与仓库身份；漏传
Session ID、换 root 或调用方提示都不能重置。缺事实检查/阻断原因、答案可从工程取得、
已有授权或存在明显安全占优方案时拒绝发问；第 11 次返回
`user_interaction_limit_reached`。Managed Workflow 只能把摘要同步到现有快照，不能建立
第二套快照。

## Code Review

`wuyong-codereview` 是 Wizard 可按需调用的实际 Reviewer 工具，不是公开入口。

独立 Review 仅在公共接口、协议、持久化格式、安全、权限、认证、并发、资源生命周期、迁移、大范围跨模块重构、发布准备或用户明确要求时触发。普通小改动由实施者检查 Diff、测试和明显影响。
其中全局系统风险审查与 Task / Scope Compliance Review 保持独立结论；后者检查
Acceptance 完整度、原始目标、额外行为/重构/依赖/配置、Changed File 映射、同文件内
夹带修改和语义 `out_of_scope`。正式 bundle 固定真实 Diff，并绑定同一
Verification/Scope/task diff；任一方向失败都阻断最终 `pass`，证据不足写
`INCONCLUSIVE`。

## Workflow Runtime

`wuyong-workflow-runtime` 仅用于：

- 跨会话恢复；
- 多阶段长任务；
- 多个真实独立 Work Unit；
- 用户显式要求 Workflow；
- 有界自动恢复；
- 持久化 Evidence。

保留的恢复限制：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

Direct Execution 不分配任务号，不创建 Context/Artifact，不进入 Workflow Admission。

## Delegation

真实委派的最小证据：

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

并发前必须检查路径冲突并指定 Integration Owner。一个 runtime thread 同时只能拥有一个 inflight assignment。没有真实 subagent 能力时，普通任务自动降级为单 Agent 连续执行；只有用户明确要求真实并行为硬前提时才阻断。

## Policy 与工具边界

以下边界由确定性工具或 Gate 维护：

- Path Boundary；
- Repository Scope；
- Credential Boundary；
- Production Boundary；
- Git Write Authorization；
- Worktree Adapter；
- CLI-Anything Adapter；
- Publish/Human Ownership Gate。

普通仓库内工程请求可以隐式 `allow / explicit-user-engineering-request / current-repository-only`。只有 `needs_user_decision|block` 对用户可见。

## Project Initialization

`wuyong-task-init` 是第 30 个内部 Module，只由 Wizard 的 `project-init` route 按需加载，
不公开 discoverable，也不增加公开菜单或生命周期。它支持：

```yaml
task_init_action: initialize | refresh | validate
```

- `initialize` 生成项目画像、scope policy、命令目录、验证配置和 init manifest；
- `refresh` 按独立授权刷新项目资料，并组合 `wuyong-code-map` /
  `wuyong-business-map` 的既有能力；
- `validate` 只读检查结构、引用、新鲜度、范围建议、命令和验证配置。

项目配置、`.code-map/**`、业务知识根和 `AGENTS.md` 受管理区域的写入授权互不替代。
项目画像、地图、知识候选或 scope policy 都只是 evidence/建议，不授予当前或未来任务
写权限，也不能替代 Scope Lock、Test Evidence 或 Verification Gate。
统一术语只投影现有业务知识或可追溯代码/用户证据；重要决策入口只有在改变成本高、
背景难理解且存在真实方案取舍时记录。不创建空术语/ADR 文件，也不增加第六个强制产物。

## Domain Capabilities

与通用执行方法无关的领域能力保持按需：

- `wuyong-code-map`；
- `wuyong-business-map`；
- `wuyong-check-version`；
- `wuyong-diagram-designer`；
- `wuyong-interface-designer`；
- `wuyong-frontend-business-map`；
- `wuyong-chrome-access`。

领域能力只有在任务确实需要时读取，不在 Wizard 启动时扫描。

## Verification

Verification Gate 是唯一完成权限。每个 Acceptance 必须关联：

- 实际命令；
- 完整输出或可恢复 evidence link；
- exit code；
- `pass|partial|blocked|unverified|waived_by_user` 决策。

未运行验证、验证失败、Worker 自报完成，均不得写成 `pass`。

## Legacy Inputs

旧 Superpowers 请求只归一化到 Wizard 内建严格执行：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
```

旧 `-s|--supervisor` 只记录 `blocked-control-plane-removed`，随后回退普通 Wizard route；不会启动、附着或恢复旧控制平面。
