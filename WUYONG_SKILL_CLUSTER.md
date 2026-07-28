# Wuyong Skill Cluster

本文只描述当前有效架构。版本细节以 `wuyong-skill-versions.md` 和各 Skill 的
`VERSION` 为准；历史发布说明仅用于追溯，不参与当前路由决策。

## 设计基线

本集群面向强自主工程模型设计：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

设计目标是减少强模型不需要的流程负担。普通工作不要求固定粒度步骤、预写完整实现、
逐小项确认、全量 Skill 扫描、重复解释或形式化角色扮演。模型直接理解目标、检查仓库、
完成修改并以真实命令证据收口。

## 唯一公开入口

唯一公开任务入口是：

```text
$wuyong-task-wizard <task>
```

用户直接描述任务，不需要选择公开菜单、route id 或内部工具。Wizard 只承担六项职责：

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

唯一公开工程任务恢复别名是 `$wuyong-task-resume [<task_id>]`。它只读消费当前项目
canonical snapshot，并归一化回 Wizard resume/preflight；不建立第二套生命周期，也不
替代 Codex 原生 `/resume`。宿主从当前 workspace 解析内部 wrapper 的 implementation
root 与 project slug，不把实现参数暴露为用户必须记忆的调用合同。

Wizard 不规定模型如何推理、调试或编写代码，也不因任务进入 Wizard 就自动创建计划、
任务编号、持久化目录、reviewer、worktree 或 agent cohort。

## 默认路径：Direct Execution

只读分析、healthcheck、单个 Bug、小功能、单模块修改、文档修改、测试补充，以及依赖
清晰的普通中等任务，默认连续执行：

```text
Instruction Analysis
→ Risk Classification / Authorization Boundary
→ Native Execution
→ Verification Gate
→ Final Reporting
```

Direct Execution 的默认合同：

- 必要计划只在模型内部形成，不展示、不保存，也不要求用户确认；
- 不分配任务编号，不创建 `codex_context`、`codex_artifact` 或 runtime ledger；
- 不进入 Managed Workflow，不因形式要求启动 reviewer 或创建 worktree；
- 当前仓库内已获授权的调查、编辑、测试和验证连续完成；
- 只有缺少会改变正确性的业务信息，或触及凭据、生产、不可逆数据、仓库外写入、
  未授权 Git 发布等高风险边界时才暂停询问。

关键决策协议固定为：

```yaml
default_user_interactions: 0
max_user_interactions_per_task: 10
```

Wizard 先查工程事实，再决定是否询问。明显安全、可逆、不扩围且符合仓库约定的占优方案
自动采用；一次交互只解决一个真正的业务、范围或高风险决定。Decision Gate 在首次需要
提问时才于仓库外懒加载，按宿主签发的任务身份和仓库身份找回唯一 active Session，
去重未解决问题并阻断第 11 次问题；漏传 ID 或换目录不能重置。该计数与 Managed
Workflow `max_iterations` 完全分离。

所有写任务在第一次写入前创建仓库外临时 Scope Session，从真实 Git `-z` 状态记录
HEAD、Dirty Patch 和初始范围；预期文件外首次写入先执行 `authorize-path`，其中
Material Expansion，以及除确定性测试伴随文件和工具证明的真实 rename pair 外的普通
生产文件或非确定性支持文件，还必须先用 `authorize-expansion` 把用户授权绑定到当前
Session。禁止预加载或事后补授权。最终
Changed File 和绑定文件状态的 `task_diff_sha256` 从实际 Git Diff 计算并映射
Acceptance，调用者 Claim 不能替代事实。
普通 `required_support` 不自动扩展生产源码。该合同不创建任务号、Artifact、Worktree
或完整 Slice Contract。

Scope Contract 可选记录 `primary_output`、`in_scope`、`out_of_scope`、`constraints`、
`assumptions` 和 `resolved_decisions`，并绑定同一摘要。v2 的语义范围与
`expected_write_paths/roots/no_touch` 文件范围分离；首次写入前只接受可信 Decision
receipt 更新原 Session，写入后合同冻结，不能新建 Session 绕过。

`expected_write_roots` 是递归初始授权和监控根，但始终服从 `no_touch`；初始具体路径
及递归根内后代不消耗 unexpected module budget。用户明确接受某个任务前 Dirty File
的当前内容时，Scope Session 必须签发绑定该文件 baseline/current fingerprint 的正式
receipt，Verification 只接受同一 live audit 的 receipt，并把结论降级为
`waived_by_user`。receipt 中的全局 Diff hash 仅作签发 provenance；该文件自身后续变化
会使 receipt 失效，其他合法任务文件继续由完整任务 Diff 独立审计。

仅当用户明确要求计划、任务跨仓库或多模块且边界复杂、存在高风险步骤、需要真实并行
ownership、需要跨会话恢复，或长任务需要方向同步时，才显示简短计划。

## 按触发进入 Managed Workflow

仅在以下条件之一成立时进入 Managed Workflow：

- 用户显式要求 workflow、bounded loop、持久化、恢复或接管；
- 多阶段长任务必须跨会话继续；
- 存在多个真实、独立且需要协调的 work units；
- 需要有界自动恢复、Failure Fingerprint、Unknown Outcome Reconciliation 或持久证据链接。

普通任务不能仅为记录流程而升级。持久路径固定为：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`CONTEXT_ROOT` 只存摘要、handoff、manifest 和 artifact links；raw log、trace、截图、
视频、JSON dump、二进制文件及完整测试输出进入 `ARTIFACT_ROOT`。

有界恢复沿用以下上限：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

任何状态记录都只是证据输入，不能替代 Verification Gate。

## 工程执行规则

### 原生测试证据

测试工具先发现并复用项目原生结构，例如 `tests/`、`test/`、`src/test/java/`、
`*.spec.ts`、`*.test.ts`、`*_test.go`、Rust inline tests、CMake test targets 或
`.Tests` project；集群不强制所有项目迁移到同一种目录。

验证按变更风险选择：

| 变更类型 | 首选证据 |
| --- | --- |
| Bug 修复 | 稳定复现、回归测试、修复后同路径验证 |
| 协议、算法、状态机 | TDD、边界与不变量测试 |
| 公共 API、兼容性 | 契约测试和回归测试 |
| 安全、认证、权限 | 正向验证与 Negative Case |
| 数据迁移 | 正向、边界、失败与回滚验证 |
| 普通业务逻辑 | 行为测试 |
| UI 视觉 | Render、E2E 或明确人工验收 |
| 配置、构建 | 解析、Build、启动或 smoke test |
| 文档 | 格式、链接、生成或仓库检查 |

行为变更必须有 source/test mapping、可信替代验证，或用户明确给出的
`waived_by_user`。Waiver 只豁免指定范围，不能写成 verified。

### Bug 与诊断

先建立稳定复现或可信失败信号，再收集证据、定位最可能根因、逐个验证主要假设，最后做
最小安全修复和回归验证。连续三次同类修复失败后停止叠加补丁，重新检查架构、环境和
前提。诊断只采集和报告证据，不得成为产品、构建、启动、存储准入或运行时阻断门禁。

### 高风险独立 Review

普通小改动由实施者检查 diff、相关测试和明显影响。以下变更必须由独立 reviewer 检查：

- 公共接口、协议、持久化格式；
- 安全、权限、认证、token、parser、sanitizer、crypto；
- 并发、资源生命周期、状态机；
- 数据迁移；
- 大范围跨模块重构；
- 发布或合并准备；
- 用户明确要求独立 review。

reviewer 使用 fresh-minimal 上下文：任务合同、diff 摘要、变更文件、acceptance matrix、
验证结果、已知风险和证据链接。意见必须先与代码库事实核对，再决定接受、修改或驳回。

全局系统风险 Review 与 Task / Scope Compliance Review 分开结论。合规方向核对
Acceptance、原始目标、未请求行为/重构/依赖/配置、Changed File 映射、同文件内夹带
修改和语义 `out_of_scope`；正式组合入口把 semantic hunk 绑定固定真实 Diff，
Acceptance 绑定同一 Verification/Scope/task diff。任一方向失败都阻断最终通过，缺
合同或证据时写 `INCONCLUSIVE`。

## 独立 Work Unit 与并发

并发只用于没有共享写状态和路径冲突的独立 work units。每个派发至少记录：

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

同一 runtime thread 同时只能持有一个 inflight assignment。所有 inflight work units 在
进入终态或完成 cleanup 前持续参与冲突检查；`stale` assignment 必须先 cleanup 或
reattach，不能直接复用 runtime identity。调度只表达 `parallel-independent preference`，
不维护固定并发数或池化调度合同。

若宿主没有真实 delegation 能力，自动降级为 single-agent 连续执行，不阻断普通任务。
只有用户把真实并行明确设为硬前提时才报告 blocked。Worker 不 commit、不 push，其结果
也不能替代测试和 Verification Gate。

大任务切片必须从入口贯通到可独立演示或验证的结果，并记录 `blocked_by`、
`demo_or_verify`、`business_value` 与 `integration_owner`；只有依赖全部完成的切片才
执行。普通小任务不加载完整协议。无法纵向拆分的机械迁移采用
`expand → migrate in bounded batches → contract`。

## 保留的运行工具

### `wuyong-runtime-foundation`

共享的确定性运行基础设施，按需提供：

- runtime core：slice、wave、work unit 状态与事件记录；
- spawn driver：请求真实 agent delegation，并记录可核验 runtime identity；
- Git isolation：在授权和边界允许时准备隔离工作区；
- agent result cache：缓存 worker/verifier 的证据输入；
- runner primitives：有限、确定性的 pipeline、fan-out、join、scan、cache、synthesis
  和 closeout 原语。

它不是第二个公开入口，不拥有完成权限，不执行 AI 临时生成的任意脚本，不恢复已移除的
Supervisor、broker、bridge、浏览器控制面或 worker pool。

### `wuyong-workflow-runtime`

这是显式 Managed Workflow modifier。只有被触发的复杂、长时、恢复或 loop 路径才加载。
它负责编译 workflow contract、分解 work units、持久化状态、协调受限重试与结果对账，
并把候选结果交给 Verification Gate；它不自行宣告 done。

### `wuyong-codereview`

这是 Wizard 按需调用的实际 review 工具，用于 diff、PR、branch 或 commit 的高级审查，
包含影响链检查、fresh-context review、安全触发检查和验证证据核对。它不是公开任务入口，
普通低风险修改也不强制加载。

### internal `wuyong-task-init`

这是 30 个内部 Module 之一，只在用户明确要求项目级初始化、刷新或检查时由 Wizard 的
`project-init` route 加载。它把请求归一化为 `initialize|refresh|validate`：

- `initialize` 为已有或新建工程建立项目画像、scope policy、命令目录、验证配置和
  freshness manifest；
- `refresh` 按已授权目标刷新上述资料，并可组合 `wuyong-code-map` 与
  `wuyong-business-map` 的既有能力；
- `validate` 只读检查结构、引用、新鲜度、范围建议、命令和验证配置。

项目目录、`.code-map/**`、业务知识根与 `AGENTS.md` 受管理区域的写入授权彼此独立；
项目初始化产物只是后续任务的 evidence/建议输入，不授予当前或未来写权限。该 Module
不公开 discoverable、不显示为菜单项，也不改变 8 个公开 Skill 或 Wizard 唯一入口。
项目画像可以引用既有统一术语和重要决策记录；`role/authoritySource` 区分 Business
Map projection、用户维护的 authoritative input 与 proposal，不形成平行事实源。只有
改变成本高、背景难理解且有真实方案取舍时才记录决定；
不创建空术语/ADR 文件，也不增加第六个强制初始化产物。

## Verification Gate

完成状态只能来自真实证据：

```text
pass | partial | blocked | unverified | waived_by_user
```

- 未运行能证明 acceptance 的命令，不得写 completed 或 pass；
- 未检查完整输出与退出码，不得写 pass；
- worker 结果、缓存、计划、自评和 checklist 不能替代验证；
- 测试通过但要求的 Build 失败，整体不能是 pass；
- 每项 acceptance 都必须映射 evidence，缺失项直接报告。
- Verification 命令前后都从 Git 重新审计 actual diff 和 `task_diff_sha256`；Claim 不一致、未映射、
  目录级 `no_touch`、未授权 Dirty Patch、非法 reason/authorization source、未授权
  Material Expansion，或命令生成新文件、删除/重命名、改写同一已授权文件均阻断 `pass`。

有 diff 时，最终收口前还必须执行 Change Impact Review；无 diff 时标记不适用。最终报告
列出结果、变更文件、主要修改、实际验证命令及结果，并仅在存在时列出剩余风险。未验证
必须明确写 `unverified` 和原因。

Path Boundary 只决定能否访问，Scope Lock 决定是否应当修改；允许整个目录不表示目录中
任意文件都属于当前任务。完整 Slice Contract 仅用于 Managed Workflow、large-playdown、
takeover 和 `execution.runtime`，普通 Direct Execution 不默认加载。

## 仓库与发布边界

- 本地源码边界仅包括 `wuyong-skill-versions.md` 注册的根级 `wuyong-*`；
- 每个 repo-managed Skill 必须有 `SKILL.md`、`VERSION`、`skill.capability.json`
  和版本注册项；
- `registry/wuyong-skill-capabilities.json` 是派生文件，不是版本 source of truth；
- 第三方源码不得复制到本仓库，外部信息只保留来源、审计或采纳结论；
- 默认不 commit、不 push、不 force push；新分支只接受用户当前显式创建指令，且不得以明示、暗示、建议、咨询或询问命名等方式推动创建；
- 创建 PR 永久禁止；commit、push、publish、生产操作和不可逆迁移分别遵守对应授权与发布门禁。

## 简短历史索引

- v0.x–v1.x：形成任务入口、诊断纪律、测试与 closeout 基础；
- v2.x–V5.x：补充任务恢复、路径边界、确定性规则和 agent-friendly 工程支持；
- V7.x：形成自适应并发、唯一 assignment 与真实 runtime identity 合同；
- V8.x：确立 native-first、Direct Execution 默认路径、按触发 Managed Workflow，
  并将共享运行能力收敛到 Runtime Foundation。

历史 release notes、audit 和旧 prompt 只用于追溯。它们与当前 `README.md`、
`AGENTS.md`、`wuyong-task-wizard/SKILL.md` 冲突时，以当前合同为准。
