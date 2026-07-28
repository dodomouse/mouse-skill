# Mouse Skill

Mouse Skill 是面向 AI 读取和维护的个人 Codex skill 源码仓库。仓库只维护登记在
[`wuyong-skill-versions.md`](./wuyong-skill-versions.md) 中的根级 `wuyong-*`
源码；第三方 skill 只记录来源和采用结论，不 vendor 源码。

AI 进入本仓库后先读本 README，再读：

- [`AGENTS.md`](./AGENTS.md)：Codex 和通用 agent 的执行约束。
- [`CLAUDE.md`](./CLAUDE.md)：Claude Code 的补充约束。
- [`CUSTOM_SKILL_SPEC.md`](./CUSTOM_SKILL_SPEC.md)：新增或维护 `wuyong-*` 的规范。
- [`WUYONG_SKILL_CLUSTER.md`](./WUYONG_SKILL_CLUSTER.md)：当前集群架构。

## 设计基线

Mouse Skill 优先服务强自主工程模型，不为弱模型兼容保留低颗粒认知流程：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

这意味着普通工程任务不要求 2～5 分钟步骤、预写完整代码的计划、逐阶段重复解释、
逐小任务确认、每任务一个 agent、双重形式化 review、全量 Skill 启动扫描或每次回复前
宣布正在使用的 Skill。弱模型可以 best-effort 使用，但不会反向扩大强模型的流程成本。

## 唯一公开入口

唯一公开任务入口是：

```text
$wuyong-task-wizard <task>
```

显式 workflow、bounded loop 或 habit profile 仍由 Wizard 归一化，不建立另一个公开任务
入口。用户直接描述目标，不需要选择公开菜单、route id 或内部工具名称。

唯一公开工程任务恢复别名是 `$wuyong-task-resume [<task_id>]`。它只读校验当前项目
canonical snapshot，然后回到同一 Wizard resume/preflight 生命周期；它不是第二个任务
执行入口，也不替代 Codex 原生 `/resume`。宿主从当前 workspace 解析内部 wrapper
所需的绝对 implementation root 与 project slug，用户无需提供实现参数。

Wizard 只承担六项职责：

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

Native GPT-5.6 Sol+ execution 是默认执行者，不是 Wizard 需要包装的方法论。Wizard 不教
模型如何思考、写计划、写代码或逐行调试，也不强制为每个任务创建文档、workflow、
agent 或 worktree。本仓不安装、不调用也不依赖外部工程方法 Skill；旧名称只用于识别
历史输入并归一化到当前 Wizard 合同。

所有写任务始终受轻量 Scope Lock 约束：

```text
读取可以扩大到理解问题所需的范围；
写入只能覆盖用户明确要求的结果，以及没有它就无法完成该结果的最小必要支持修改。
```

每个真实 Changed File 必须映射当前 Acceptance；范围外问题只报告、不顺手修复。
Scope Session 位于仓库外临时目录，写入前执行 `authorize-path`，Material Expansion
必须经 `authorize-expansion` 写入当前 Session 的授权记录，Verification 前后重新审计
完整任务 Diff 指纹；Direct Execution 不增加任务号、Artifact、完整 Slice Contract 或
固定用户确认。

`expected_write_roots` 是递归初始授权和监控根，但不能覆盖 `no_touch`；初始具体路径和
递归根内后代不消耗 unexpected module budget。若用户明确接受任务前 Dirty File 的当前
内容为 authoritative final state，必须由当前 Scope Session 签发内容绑定 receipt，
最终状态降级为 `waived_by_user`；receipt 只因该文件自身再次变化而失效，其他合法任务
文件仍由完整任务 Diff 独立审计。

轻量 Scope Contract 向后兼容地记录 `primary_output`、`in_scope`、`out_of_scope`、
`constraints`、`assumptions` 和 `resolved_decisions`，并全部绑定
`scope_contract_sha256`。v2 中 `in_scope/out_of_scope` 是业务语义，文件范围独立由
`expected_write_paths`、`expected_write_roots`、`no_touch` 与实际 Diff 管理。可信
Decision receipt 可在首次产品写入前更新既有 Session；写入后合同冻结，不能新建
Session 或事后补授权绕过。已授权文件内的无关整理仍是范围扩大。

## 默认执行路径

普通只读分析、healthcheck、单 bug、小功能、单模块或文档修改、普通测试补充，以及依赖
清楚的中等任务走 Direct Execution：

```text
Instruction Analysis
→ Risk Classification / Authorization Boundary
→ Native Execution
→ Verification Gate
→ Final Reporting
```

Direct Execution 默认：

- 内部形成必要计划，但不显示、不保存，也不要求用户批准；
- 不创建任务编号、`codex_context`、`codex_artifact` 或 runtime ledger；
- 不进入 Managed Workflow，不启动 reviewer agent，不创建 worktree；
- 当前仓库内的调查、修改、测试和验证连续执行，零额外确认；
- 只有真实业务歧义或风险边界才暂停询问。
- Path Allowed 不等于 Task In Scope；任务前 Dirty Patch 受到确定性保护。

关键决策协议保持：

```yaml
default_user_interactions: 0
max_user_interactions_per_task: 10
```

提问前先查代码、测试、配置、文档、历史、地图、知识和运行证据。可从工程取得的事实、
普通技术取舍和明显安全占优的可逆方案由模型直接决定；只有不同答案会实质改变业务结果、
目标、Acceptance、范围或外部/不可逆风险，且无可靠工程答案和安全默认项时，才一次询问
一个决策维度。第 11 次问题由 Decision Gate 以
`user_interaction_limit_reached` 阻断。该计数与 Managed Workflow
`max_iterations` 完全独立。计数绑定宿主签发的 `task_interaction_id` 与仓库身份，
漏传 Session ID 或更换临时目录都不能重置；普通任务不创建 Decision Session。

只在以下情况向用户显示最多五项的短计划：

```yaml
goal:
approach:
affected_areas:
verification:
risks:
```

- 用户明确要求计划；
- 跨仓库或多模块，需要说明边界；
- 有高风险步骤，需要先披露；
- 需要真实并行，必须定义 ownership；
- 需要跨会话恢复；
- 长任务中用户需要了解当前方向。

多个合理技术方案本身不是询问理由。只有不同选择会改变业务结果、缺少必要业务规则、
需求互相冲突、范围无法确定，或涉及不可逆数据、成本、生产、凭据、Git 发布授权时，
才请求最小必要决策。

## Managed Workflow

仅在以下情况进入 Managed Workflow：

- 用户显式要求 workflow、bounded loop 或持久化；
- 多阶段长任务需要跨会话恢复；
- 存在多个真实、独立且需要协调的 work units；
- 需要有界自动恢复或持久化 evidence。

Managed Workflow 保留：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

它负责持久化状态、Resume、Failure Fingerprint、Unknown Outcome Reconciliation 和 Evidence
Links。普通任务不得为了流程记录自动进入 Workflow，也不分配任务号。

持久化路径使用：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`CONTEXT_ROOT` 只存摘要、handoff、manifest 和 artifact links；raw log、trace、截图、
视频、JSON dump 和二进制证据进入 `ARTIFACT_ROOT`。Direct Execution 不创建这些目录。

大任务切片从入口贯通到可独立演示或验证的结果，并显式记录 `blocked_by`、
`demo_or_verify`、`business_value` 和 `integration_owner`；只有依赖全部完成的切片才
执行。普通小任务不加载完整协议，也不要求用户逐片批准。无法纵向拆分的机械迁移采用
`expand → migrate in bounded batches → contract`，每批保持可验证。

## 内部项目初始化编排

用户明确要求初始化、刷新或检查项目级 Agent 开发资料时，Wizard 可在内部归一化为
`project-init` route，并按需加载非公开的 `wuyong-task-init` Module：

```yaml
task_init_action: initialize | refresh | validate
```

- `initialize` 面向已有或新建工程生成项目画像、范围建议、命令目录、验证配置和新鲜度
  manifest；只有取得项目目录写入授权后才写入五个项目级配置。
- `refresh` 按已授权目标刷新项目画像、命令/验证配置，以及可选的代码地图或业务知识。
- `validate` 只读检查结构、引用、新鲜度、scope policy、命令目录、验证配置和受管理的
  Agent 说明。

该 Module 组合 `wuyong-code-map` 与 `wuyong-business-map` 的既有合同，不复制第二套
图谱或知识格式。项目配置、`.code-map/**`、业务知识根和 `AGENTS.md` 受管理区域分别需要
对应写入授权；项目画像或 scope policy 只提供建议，不授予当前或未来任务写权限。它不
修改产品源码，不自动安装依赖、`git init`、创建分支、commit、push、PR 或发布，也不改变
“8 个 discoverable Skill、`wuyong-task-wizard` 唯一公开任务入口”的边界。

项目画像可引用已有统一术语与重要决策记录；`role/authoritySource` 区分 Business Map
projection、用户维护的 authoritative input 与 proposal，不成为平行事实源。只有改变成本高、
背景外人员难理解且存在真实方案取舍时才记录重要决定。初始化不会创建空
`CONTEXT.md`/`docs/adr/`，仍只强制生成原有五个基础产物。

## 工程规则

### Bug

先稳定复现或建立可信失败信号，再收集证据、定位最可能根因、每次验证一个主要假设，
最后做最小安全修复和回归验证。连续三次同类修复失败后停止叠加补丁，重新评估架构、
环境或前提。

### 测试

测试证据工具发现并复用项目原生测试结构，不强制创建统一 `test/`：

- `tests/`、`test/`
- `src/test/java/`、`src/test/kotlin/`
- `*.spec.ts`、`*.test.ts`
- `*_test.go`
- Rust inline tests
- CMake test targets
- `*.Tests` project

测试策略由风险决定：

| 变更类型 | 首选验证 |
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

行为修改必须有 source/test mapping、有效替代验证或明确
`waived_by_user`。Waiver 只豁免指定范围，不能写成 verified。

### Review

普通小改动由实施者检查 diff、相关测试和明显影响。以下情况强制独立 review：

- 公共接口、协议、持久化格式；
- 安全、权限、认证；
- 并发和资源生命周期；
- 数据迁移；
- 大范围跨模块重构；
- 发布或合并准备；
- 用户明确要求。

Review 意见先验证代码库事实，再决定接受、修改或反驳。

全局系统风险 Review 与 Task / Scope Compliance Review 独立判定。后者检查每项
Acceptance、实现与原始目标、未请求行为/重构/依赖/配置、Changed File 映射、同文件内
夹带修改和 `out_of_scope`。普通低风险任务由实施者轻量自检；高风险、发布准备或用户
明确要求时使用 fresh-minimal 独立上下文。任一方向失败都不能被另一方向通过掩盖；
缺任务合同返回 `INCONCLUSIVE`。

## 真实工具能力

强模型推理不能替代以下工程实现：

- Verification Evidence：实际运行测试、Lint、Typecheck、Build 或其他验收命令，检查完整
  输出和退出码，并把 Acceptance 映射到 Evidence。
- Runtime State / Resume / Recovery：持久化状态、恢复、有界重试、失败指纹、无进展熔断
  和未知结果对账。
- Real Delegation / Conflict Control：真实 agent identity、路径 ownership、依赖、冲突、
  集成 owner 和 worker result evidence。
- Tool / Permission Boundary：Path Boundary、仓库范围、凭据、生产、Git 写授权、worktree、
  CLI-Anything 和 Publish / Human Ownership Gate。

并发只用于没有共享写状态、没有路径冲突的独立 work units。最小记录为：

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

没有真实 delegation 能力时自动降级为单 agent 连续执行，不阻断普通任务；只有用户明确把
真实并行设为硬前提时才报告 blocked。Worker 不 commit、不 push，其结果也不能替代
Verification Gate。

Worktree 由风险、并发写入和当前工作区状态决定。普通小任务、只读分析或宿主已隔离时使用
当前工作区；创建分支仍受目标仓库规则和 Git 授权边界约束。

## Verification Gate

完成状态只能是：

```text
pass | partial | blocked | unverified | waived_by_user
```

- 未运行能证明 Acceptance 的真实验证，不得写完成。
- 未检查命令输出和退出码，不得写 pass。
- Worker、缓存、计划、自评或 checklist 不能替代验证证据。
- 测试通过但要求的 Build 失败，结果不能是 pass。
- 每项 Acceptance 都必须有 Evidence；缺失项直接报告。

最终报告保持简短：

```text
结果
主要修改
验证结果
剩余风险（仅存在时）
```

有改动时列出变更文件；未验证时明确写 `unverified` 和原因。

## 已移除外部方法的遗留输入

用户提及旧名称时只做 legacy normalization：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
```

并提示：`外部方法支持已移除，本任务使用 Wizard 内建的严格工程规则执行。`

legacy normalization 只保留历史源码的 GitHub 官方上游只读来源：
[`obra/superpowers`](https://github.com/obra/superpowers)。该来源不进入本仓执行路径；
不得复制上游 Skill 到本仓。

## 仓库与版本边界

- 本地源码只包括根级、已登记的 `wuyong-*`。
- 每个 repo-managed skill 必须包含 `SKILL.md`、`VERSION`、
  `skill.capability.json`，并登记到 `wuyong-skill-versions.md`。
- `registry/wuyong-skill-capabilities.json` 是派生文件，不是版本 source of truth。
- `wuyong-task-wizard` 是唯一公开入口。
- `wuyong-task-resume` 是唯一公开工程任务恢复别名，只读归一化回 Wizard 生命周期。
- `wuyong-runtime-foundation` 提供真实工具设施，不定义认知方法论。
- `wuyong-workflow-runtime` 提供复杂任务的持久化、Resume 和有界恢复，不是默认流程。
- `wuyong-codereview` 是 Wizard 按需调用的实际 reviewer 工具，不是第二个公开入口。
- `wuyong-code-map`、`wuyong-business-map`、`wuyong-check-version` 等领域能力保持独立。
- 测试证据是 Wizard 内部工具，不登记为独立 discoverable skill。

旧 release notes 和 upstream audits 只记录历史，不是活跃执行合同；与本 README、
`AGENTS.md`、当前 `wuyong-task-wizard/SKILL.md` 冲突时，以当前合同为准。

## Git 与发布

默认不 commit、不 push，不 force push。维护本 Mouse Skill 源仓库时，只有用户当前指令
显式要求创建新分支时才允许创建，所有提交默认且必须落在 `main`；只有用户显式指定并授权
其他分支时才可例外。
这是本源仓库的维护政策，不会随 Wizard 安装传播到其他目标仓库。

Wizard 操作其他目标仓库时，commit 默认写入目标仓库的当前分支，并服从目标仓库自己的
`AGENTS.md` 或同类规则。没有用户当前显式创建指令时不得创建新分支，也不得询问、暗示、
建议或咨询创建、命名新分支；依赖新分支的动作无法继续时直接报告 `blocked`。commit、
push、publish、Worktree、隔离、并发和其他工具建议都不能推导新分支授权。

创建 PR 永久禁止；即使用户请求也不得创建或通过提问寻求放行。commit、push、publish、
生产操作、凭据使用和不可逆迁移分别需要对应授权，并通过 Verification Gate 与 Human
Ownership Gate。

用户明确说 `commit`、`push` 或 `提交并 push` 时，原始指令就是已命名动作的授权；只有
范围不清或授权不完整时才补问。

## 安装与验证

安装仓库登记的 `wuyong-*`：

```bash
bash install.sh
```

```powershell
.\install.ps1
```

Windows 安装默认只读检查 Codex TUI keymap；只有用户明确要求时才使用
`--fix-codex-tui-keymap` 写配置。

常用验证：

```bash
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/run_all_checks.py --mode quick
python3 scripts/run_all_checks.py --mode full --format json --summary-only
python3 scripts/run_all_checks.py --include-install
git diff --check
git status --short
```

验证范围应匹配改动。失败、partial、blocked 或 unverified 不得包装成 pass。
