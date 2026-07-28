# AGENTS.md

## 仓库定位

本仓库是面向 AI 读取和维护的个人 Codex skill 源码仓库，维护吴勇自管理的根级 `wuyong-*` skill 源码及其所需的本地运行支持。

`README.md` 始终是 AI 入口和导航文档，必须先读。本文件包含 Codex 和通用 agent 的简短项目级执行规则。仅在通过 Claude Code 操作或需要 Claude 专属指导时读取 `CLAUDE.md`。

## 工程地图维护合同

工程地图位于 [`docs/project-map/`](./docs/project-map/README.md)，用于长期维护当前工程的
代码结构、核心逻辑和业务功能。任何准备写入本仓库的 agent，在完成 `README.md` 和本文件
的入口读取后，必须读取地图索引以及与本次变更有关的地图：

- [`CODE_STRUCTURE_MAP.md`](./docs/project-map/CODE_STRUCTURE_MAP.md)：目录、模块、入口、
  依赖方向和事实源；
- [`CODE_LOGIC_MAP.md`](./docs/project-map/CODE_LOGIC_MAP.md)：关键执行链、状态流、授权流和
  验证流；
- [`BUSINESS_FUNCTION_MAP.md`](./docs/project-map/BUSINESS_FUNCTION_MAP.md)：用户目标、
  公开能力、内部支撑能力、业务对象和边界；
- [`CHANGELOG.md`](./docs/project-map/CHANGELOG.md)：每次仓库变更的地图影响审查记录。

这是仓库级持续维护要求：

1. 每次修改源码、Skill、Module、脚本、测试、配置、CI、安装器或规范文档，都必须在
   第一次写入前把 `docs/project-map/CHANGELOG.md` 和受影响的地图文件纳入初始
   Scope Lock。
2. 目录拓扑、组件职责、入口、依赖或事实源变化时，同一提交更新代码结构地图。
3. 执行路径、状态机、数据流、授权边界、失败语义或 Verification Gate 变化时，同一提交
   更新代码逻辑地图。
4. 用户可见能力、使用场景、业务对象、公开入口、能力边界或验证缺口变化时，同一提交更新
   业务功能地图。
5. 即使三张地图正文均不受影响，也必须在 `CHANGELOG.md` 记录审查范围、`无地图正文变化`
   的理由、验证命令和提交引用；不得用只改日期或时间戳冒充地图同步。
6. 地图只描述当前有效事实。历史变化进入 `CHANGELOG.md`；推断和未验证信息必须明确标注，
   不得覆盖 registry、源码、测试和运行证据这些更高优先级事实源。

用户在本合同中已明确授权把上述地图同步作为以后每次仓库变更的必要伴随修改；它应进入
任务的初始 Scope Lock，而不是在写入后补授权。最终报告必须说明地图影响判定和实际更新的
地图文件。

## 设计基线

本仓库面向强自主工程模型设计：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - stronger-successor-models
weak_model_compatibility: best-effort
```

不得为了兼容弱模型而保留会增加默认强模型成本的低颗粒认知流程。普通工程任务不要求预写实现计划、重复解释阶段、逐步骤确认、每个微小任务分配一个 agent 或重复形式化 review。

## 公开入口与 Wizard 合同

唯一公开任务入口是：

```text
$wuyong-task-wizard <task>
```

用户直接描述目标。不得展示固定公开菜单、要求 route id，或把内部支持名称变成面向用户的选择。显式 workflow、bounded loop 或 habit 输入由 Wizard 归一化，不建立另一个公开生命周期。

唯一允许的工程任务恢复别名是 `$wuyong-task-resume [<task_id>]`。它只读恢复当前项目的
canonical snapshot 并回到现有 Wizard 生命周期，不是第二个任务入口，也不得解释为
Codex 原生 `/resume`。宿主负责从当前 workspace 解析内部 wrapper 所需的绝对
implementation root 与 project slug；不得要求用户记忆这两个实现参数。

Wizard 恰好承担六项职责：

1. Instruction Analysis
2. Risk Classification
3. Authorization Boundary
4. Optional Runtime Admission
5. Verification Gate
6. Final Reporting

原生 `GPT-5.6 Sol+` 执行是默认执行者。Wizard 不规定模型如何思考、写计划、写代码或逐行调试，也不要求每个任务都创建文档、workflow、agent 或 worktree。

## 输出语言

所有面向用户的叙述、状态更新、报告、review 和最终答复默认使用简体中文。为保持准确性，代码标识符、命令、路径、API 名、配置键、专有名词、引用输入和原始证据摘录可保留原文。仅在用户明确要求时使用英文说明。

## 不可弱化的强约束

- 禁止在浏览器中启动 OpenTest。处理 OpenTest、AutoTest 或 `opentest` 相关项目时，不得通过 Browser、Playwright、Chrome、Edge、`browser_navigate`、`start http://127.0.0.1:9010...` 或同类入口打开 OpenTest 页面。只能使用已运行的桌面客户端、用户明确指定的 `OpenTest.exe`、既有 REST/gRPC/CDP 连接或项目后端 adapter；只确认状态时先检查现有进程、端口和健康状态。此限制不阻止按任务需要验证 AutoTest 管理前端和运行中心。
- 永久禁止“诊断门禁”。不得在产品、构建、启动、存储准入或运行时路径中增加仅由诊断探针、诊断工具、私有符号可用性或环境标记决定的阻断门禁。诊断只能采集和报告证据，不得改变产品状态、替代必需测试或被计作验收 PASS。
- 未经用户当前指令显式要求，不得创建新 Git 分支。不得因功能开发、修复、隔离、Worktree、计划、提交、推送、发布或工具建议自行创建分支，也不得以明示、暗示、建议、咨询或询问命名等方式推动创建新分支；依赖新分支但未获显式指令时直接阻断。维护本 Mouse Skill 源仓库时，所有提交默认且必须提交到 `main`；只有用户在当前任务中显式指定并授权其他分支时，才允许在非 `main` 分支提交。该 `main-only` 约束是本仓库维护政策，不得传播为安装后 Wizard 对其他目标仓库的默认策略。创建 PR 永久禁止，且不得通过提问寻求放行。
- 不得运行 force push，不得把 secret、token、cookie、密码、私钥或私有 session 材料写入仓库。

## 默认直接执行（Direct Execution）

普通只读分析、healthcheck、单个 bugfix、小功能、单模块或文档修改、普通测试工作，以及依赖清楚的中等任务使用 Direct Execution：

```text
Instruction Analysis
→ Risk Classification / Authorization Boundary
→ Native Execution
→ Verification Gate
→ Final Reporting
```

Direct Execution 默认：

- 只在内部形成必要计划；不显示、不持久化，也不要求用户批准；
- 不创建任务编号、`codex_context`、`codex_artifact`、runtime ledger 或其他 artifact；
- 不进入 Managed Workflow，不启动 reviewer agent，也不创建 worktree；
- 连续执行当前仓库内的调查、修改、测试和验证，0 次额外确认；
- 只有真实业务歧义或实质风险边界才暂停询问。

关键决策遵守：

```yaml
default_user_interactions: 0
max_user_interactions_per_task: 10
```

询问前必须先查代码、测试、配置、项目文档、版本历史、代码地图、业务知识和运行证据。
只有答案无法可靠查得、不同答案会实质改变业务结果/目标/Acceptance/范围/不可逆或外部
风险、没有安全可逆且明显占优的默认项、模型不能按工程约定决定，并且缺少答案很可能做错
或必须停止风险操作时，才提出一个阻断性问题。每次只问一个决策维度。普通技术选择和明显
占优方案由模型决定；同一决定不重复计数，第 11 次问题以
`user_interaction_limit_reached` 阻断。用户交互次数不得与 Managed Workflow
`max_iterations` 共用字段、状态或失败原因。普通任务没有关键问题时不创建 Decision
Session。真实计数绑定宿主签发的 `task_interaction_id` 和仓库身份；漏传 Session ID、
更换 `session_root` 或调用方伪报整数都不能重置或冒充权威计数。

修改、修复、实现、开发、重构、优化、更新、删除冗余代码、补充测试、改造等工程动词，只授权在当前目标仓库内完成明确目标所不可缺少的最小读取、写入和本地验证。不得为常规设计、编辑、测试或阶段继续重复询问。

所有写任务始终使用轻量 Scope Lock：读取可以扩展到理解任务所需范围，写入只能覆盖用户明确结果和不可缺少的最小修改。第一次写入前必须由 `scope_guard.py create-session` 从真实 Git `-z` 状态记录 HEAD、Dirty Patch 和临时 Scope Session；预期文件外首次写入必须先执行 `authorize-path`，其中 Material Expansion，以及除确定性测试伴随文件和工具证明的真实 rename pair 外的普通生产文件或非确定性支持文件，还必须先把用户授权通过 `authorize-expansion` 绑定到当前 Session。不得在创建 Session 时预加载扩围，也不得在文件变化后补授权。Direct Execution 不因此创建任务号、Artifact、完整 Slice Contract 或 Worktree。

所有 Scope 路径必须是仓库相对 POSIX 路径。Path Allowed 不等于 Task In Scope；普通源码不能仅凭 `required_support` 自动扩展。任务前 Dirty File 默认阻断，只有明确目标且能证明原 Patch 保留时才允许。Material Scope Expansion 必须在写入前请求一次最小授权；非必要扩展不询问，只记录为范围外发现。

轻量 Scope Contract 向后兼容地记录 `primary_output`、`in_scope`、`out_of_scope`、
`constraints`、`assumptions` 和 `resolved_decisions`，并纳入
`scope_contract_sha256`。v2 的 `in_scope/out_of_scope` 是业务语义，文件权限只由
`expected_write_paths`、递归 roots、`no_touch` 与实际 Diff 管理。首次产品写入前仅接受
同仓库同任务的可信 Decision receipt 更新既有 Session；写入后合同冻结，不能新建 Session
或事后补授权绕过。即使路径已授权，同一文件内的无关整理、额外抽象或额外行为仍属于范围扩大。

仅在用户明确要求计划、工作跨仓库或复杂模块边界、必须披露高风险步骤、必须定义真实并行 ownership、需要跨会话恢复，或长任务需要方向性进度时展示短计划。存在多个合理技术方案本身不是中断执行的理由。

## 托管工作流（Managed Workflow）与委派

仅在以下情况使用 Managed Workflow：用户显式要求 workflow、bounded loop 或持久化；多阶段工作需要跨会话恢复；存在多个真实、独立且需要协调的 work units；或需要带持久化证据的有界恢复。

Managed Workflow 保留：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

持久化路径使用：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`CONTEXT_ROOT` 存储摘要、handoff、manifest 和 artifact links。原始日志、trace、截图、视频、JSON dump 和二进制证据进入 `ARTIFACT_ROOT`。Direct Execution 不创建这两个根目录。

`TASK_CONTEXT_ROOT` 只保存全局轻量任务索引、resume、lease、registry、snapshot 和链接。持久化 Managed Workflow 的 `CONTEXT_ROOT` 与 `ARTIFACT_ROOT` 必须位于当前 `<IMPLEMENTATION_ROOT>`；不得回退到旧全局 context/artifact。`KNOWLEDGE_ROOT` 仍是全局、proposal-first，未经治理和用户确认不得把 proposal 宣称为 verified knowledge。

初始化项目运行根时使用：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py init-project-runtime-roots --implementation-root <IMPLEMENTATION_ROOT> --project-slug <project_slug> --format json
```

该命令不得覆盖已有 `README.md` 或 `AGENTS.md`，不得分配任务号、写入原始证据或创建项目级 `codex_knowledge`。

并发只允许用于没有共享写状态或路径冲突的独立 work units。每次派发必须绑定唯一 ownership、验收条件、`assignment_id`，以及真实的 `runtime_agent_id` 或 `spawn_call_id`。一个 runtime thread 不得同时持有两个 inflight assignments。

大任务的切片必须形成从入口到可独立演示或验证结果的完整路径，并记录 `blocked_by`、
`demo_or_verify`、`business_value` 和 `integration_owner`；只有依赖全部完成时才执行。
不得按前端、后端、数据库、测试简单横切，也不要求用户逐片批准。无法纵向拆分的机械迁移
使用 `expand → migrate in bounded batches → contract`，每批保持可验证。

没有真实 delegation 能力时，自动由单 agent 继续执行，不得阻断普通任务。只有用户明确把真实并行设为硬前提时才报告 `blocked`。不得把角色扮演、checklist 或同会话模拟表示为真实 subagent 证据。Worker agent 不 commit、不 push，其输出也不能替代 Verification Gate 证据。

Runtime Foundation 只提供运行核心、Worktree Adapter、真实委派合同、Agent Result Cache 和固定 Runner Primitives。它必须受 Slice Contract、Policy Decision、Path Boundary、Runtime Observation Contract、Verification Gate 和发布/ownership gate 控制；不得恢复旧 Supervisor、broker、bridge 或 worktree scheduler。Runtime 原始产物只写 `ARTIFACT_ROOT`，项目内实现位于 `wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/`。

## 工程规则

### 缺陷修复（Bugfix）

先复现 bug 或建立可信失败信号。收集证据、定位最可能的根因、每次验证一个主要假设、完成最小安全修复，并运行回归验证。同一失败指纹连续三次失败后，停止叠加补丁并重新评估架构、环境或假设。

### 原生测试发现

发现并复用项目原生测试结构，不强制统一的 `test/` 根目录。例如：

- `tests/` 或 `test/`
- `src/test/java/` 或 `src/test/kotlin/`
- `*.spec.ts` 或 `*.test.ts`
- `*_test.go`
- Rust inline tests
- CMake test targets
- `*.Tests` projects

根据风险选择测试方法：稳定 bug 使用回归测试；协议、算法和状态机在适合时使用 TDD；公共 API 使用契约测试；安全、认证和权限使用 negative cases；迁移使用正向、边界和回滚验证；普通逻辑使用行为测试；UI 使用 render 或 E2E 证据；配置使用 build、启动或解析检查。

行为修改必须有 source/test mapping、有效替代验证或明确的 `waived_by_user` 范围。Waiver 不是 verified 证据。

### 评审（Review）

普通小改动由实施者检查 diff、相关测试和明显影响。以下情况必须进行独立 review：

- 公共接口、协议或持久化格式；
- 安全、权限或认证；
- 并发或资源生命周期；
- 数据迁移；
- 大范围跨模块重构；
- 合并或发布准备；
- 用户明确要求。

接受、修改或反驳 review 意见前，先根据仓库事实进行验证。

全局系统风险 Review 与 Task / Scope Compliance Review 独立判定。后者检查 Acceptance
是否完整、实现是否符合原始目标、是否增加未请求行为/重构/依赖/构建配置、每个实际文件
是否映射 Acceptance、同一已授权文件内是否夹带无关修改，以及是否违反
`out_of_scope`。普通低风险改动由实施者轻量自检；高风险、发布准备或用户明确要求时使用
fresh-minimal 独立上下文。一个方向通过不能掩盖另一个方向失败，证据不足时写
`INCONCLUSIVE`，范围外发现只报告。高风险正式审查必须从固定真实 Diff 生成 hunk
fingerprint，并把每项通过的 Acceptance 绑定同一 Scope Session、task diff 与
Verification command/evidence；调用方自报状态不能证明通过。

## Superpowers 遗留输入

`Superpowers` 只作为遗留输入标记处理：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
```

归一化后按当前 Wizard 合同执行，不建立独立的 Superpowers 执行路径或依赖。

## 仓库边界

本地源码边界是 `wuyong-skill-versions.md` fenced JSON registry 中登记的根级 `wuyong-*` 目录。不得在本仓库创建、恢复或维护非 `wuyong-*` 本地 skill 源码，也不得 vendor 第三方 skill 源码。

每个 repo-managed skill 必须包含：

- `SKILL.md`
- `VERSION`
- `skill.capability.json`
- `wuyong-skill-versions.md` 中的登记项

版本 registry 是 source of truth，其次是各 skill 的 `VERSION`。`registry/wuyong-skill-capabilities.json` 是生成的 metadata，不是版本权威。修改 skill 时遵循 `CUSTOM_SKILL_SPEC.md`。

编辑必须保持范围明确。不得把 README 的入口角色移入本文件或 `CLAUDE.md`。不得向仓库文件写入 secret 或私有 session 材料。

## 验证与证据

按变更范围运行验证。根级文档 healthcheck 通常是：

```bash
python3 scripts/run_all_checks.py --mode quick
```

更广泛的 skill、registry、prompt pack 或验证逻辑变更还可能需要：

```bash
python3 scripts/validate_skills.py
python3 scripts/docs_list.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/run_all_checks.py --mode full --format json --summary-only
```

Windows 主机如果因 SafeNet 类保护字节导致普通检查重复扫描 repo-local `.pyc`，使用：

```powershell
py -3 scripts/run_all_checks_protected.py <与 canonical run_all_checks.py 相同的参数>
```

该入口只建立仓库外随机 owner/pycache 目录并委派 canonical 检查，不放宽内部测试、超时或完成标准。正常 UTF-8 工作区继续使用 `run_all_checks.py`。

在 Windows 上检查当前 Codex profile 是否禁用 `Ctrl+T` transcript overlay：

```powershell
py -3 scripts/codex_tui_keymap_guard.py --format json
```

安装器默认只检查、不写 `config.toml`；只有用户明确要求时才使用 `--fix-codex-tui-keymap`，显式跳过时使用 `--skip-codex-tui-keymap-check`。

Verification evidence 来自实际运行相关测试、lint、typecheck、build 或其他验收命令，并检查其输出和退出状态。计划、cache、worker 报告、自审和 checklist 不能替代证据。不得把 `partial`、`blocked`、`unverified` 或 `waived_by_user` 标为 `pass`。

有 Diff 时，Verification Gate 必须在命令前后从真实 Git 状态计算 `actual_changed_files` 和绑定文件状态的 `task_diff_sha256`，并与 `claimed_changed_files` 和 `change_scope_map` 比较。漏报/虚报、未映射文件、目录级 `no_touch`、未授权 Dirty File、非法 reason/authorization source、未授权 Material Expansion，或验证命令生成新文件、删除/重命名、改写同一已授权文件，均阻断 `pass`。

存在 diff 时，在最终收口前执行 Change Impact Review。Direct Execution 可在内存中维护 acceptance matrix 和完成决定，不得仅为证明 gate 已发生而创建 artifact。

Runtime Observation Contract 只允许受控的只读日志、healthcheck、console、network trace、进程、端口和脱敏只读数据观察。任何会改变状态的观察、写凭据或生产动作仍需独立 Policy Decision 与用户授权；原始观察必须留在 `ARTIFACT_ROOT`。

## Git 策略

默认不 commit、不 push。只有用户当前指令显式要求创建新分支时才允许创建；否则不得创建，也不得询问、暗示、建议、咨询是否创建或如何命名新分支。维护本 Mouse Skill 源仓库时，所有提交默认且必须落在 `main`；只有用户在当前任务中显式指定其他现有分支，或明确命令创建并使用新分支时，才允许在非 `main` 分支提交。任务规模、工作区隔离、功能开发、缺陷修复、执行计划、Worktree、发布流程或工具建议均不得自行改变本仓库的提交分支。不得 force push，不允许创建 PR。

上述 `main-only` 规则仅适用于本 Mouse Skill 源仓库，不是 Wizard 对任意目标仓库的通用分支策略。Wizard 操作其他目标仓库时，默认提交到该目标仓库的当前分支并服从目标仓库自己的规则；新分支仍只接受用户当前指令的显式创建要求。任何 PR、commit、push、publish、Worktree、隔离或并发请求都不构成新分支授权，缺少显式指令时不得以任何问题、选项、提示或安全替代推动创建。Wizard 在任何目标仓库都不创建 PR。

用户直接要求 commit、push 或两者，即只授权所点名的动作和范围。仅在 package 含义不清、包含允许范围外路径，或请求的动作未获授权时再次询问。用户指定 release branch 时留在该分支。

从旧 `release/V*` 向前同步时，先执行：

```bash
python3 scripts/wuyong_forward_sync.py plan --base <Vx.y>
```

未经明确授权，不得 checkout、cherry-pick、创建 worktree、commit 或 push 更高版本 release branch。

## 完成标准

最终输出必须列出变更文件、概述实际修改、列出验证命令及结果，并在存在时说明剩余风险。未运行验证时，必须写明 `unverified` 并解释原因。

## 不确定时

默认先只读检查，再询问最小必要决策。优先依据 `README.md`、`WUYONG_SKILL_CLUSTER.md`、`CUSTOM_SKILL_SPEC.md`、`wuyong-skill-versions.md` 和相关 `SKILL.md`，不得凭空假设。
