# AGENTS.md

## 仓库定位与入口

本仓库维护吴勇自管理的根级多宿主 `wuyong-*` skill 及其确定性运行支持，统一支持 `Codex`、`Claude Opus（Claude Code）` 与 `Gemini（Gemini CLI / Antigravity）`。环境是事实源：按任务读取 registry、schema、源码与验证入口，不把 `README.md` 设为每次启动必读；`AGENTS.md` 是唯一权威执行规则事实源，Claude Code 宿主适配见 `CLAUDE.md`，Gemini CLI / Antigravity 宿主适配见 `GEMINI.md`（仅在对应宿主专属任务时按需读取）。

仓库面向强自主工程模型：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

不要用 Skill 重复教授普通分析、计划、拆分、接口设计、测试整理、环境诊断、review、并发
选择或总结方法。Skill 只承载用户规则、确定性保护、持久化、宿主适配、外部访问和真实证据。

## 工程地图合同

工程地图按任务相关性加载，不是每次写入的启动门禁：架构、拓扑或事实源变化读取并更新
`CODE_STRUCTURE_MAP.md`；执行、授权、状态或验证流变化读取并更新 `CODE_LOGIC_MAP.md`；用户
可见业务能力变化读取并更新 `BUSINESS_FUNCTION_MAP.md`。普通小 Bug、局部测试、注释和不改变
地图事实的修改无需加载全部地图。

只有地图事实真实变化时才更新对应地图和 `docs/project-map/CHANGELOG.md`。不得为了流程给一个
普通代码修改附加空洞的地图或 CHANGELOG 修改；地图只投影当前事实，历史仅进入 CHANGELOG。

## 公开入口

唯一公开任务入口（按宿主前缀等价调用）是：

```text
$wuyong-task-wizard <task>   # Codex
/wuyong-task-wizard <task>   # Claude Code / Gemini CLI
@wuyong-task-wizard <task>   # Gemini / Antigravity（或渐进式 Skill 激活）
```

唯一恢复别名是 `$wuyong-task-resume [<task_id>]`（或 `/wuyong-task-resume`、`@wuyong-task-resume`）。它只读校验当前工程 canonical snapshot，
并回到同一 Wizard 生命周期；不是第二套状态机，也不是各宿主原生 `/resume`。
安装范围支持 `--scope user|codex-home|claude-home|gemini-home|repo`（`user` 默认 `~/.agents/skills` 由 Codex 与 Antigravity/Gemini 共享，`claude-home` 为 `${CLAUDE_CONFIG_DIR:-~/.claude}/skills`，`gemini-home` 为 `${GEMINI_CLI_HOME:-~/.gemini}/skills`）；`codex_context` 与 `codex_artifact` 保持为跨宿主稳定的工程本地运行目录名。

Wizard 恰好负责：Instruction Analysis、Risk Classification、Authorization Boundary、
Optional Runtime Admission、Verification Gate、Final Reporting。普通任务由模型原生执行；
不得展示 route 菜单或要求用户选择内部能力。

方案讨论必须保持独立判断：把用户的判断和假设视为待验证 claim，而不是默认事实。以仓库事实、
可复现实证、约束和权衡为依据，主动指出错误前提、反例、隐含成本与更优替代方案；禁止谄媚、
拍马屁、迎合式同意或无证据赞美，但不为反对而反对。证据不足时明确不确定性；除非目标有歧义、
不安全或未授权，不得借挑战前提改写用户目标。

退役调用名与外部 provider 标记仅由 `internal-modules/legacy-invocation-map.json`
无状态归一化，不加载旧 Skill、不创建 artifact、不增加确认或生命周期。

## 默认 Direct Execution

普通分析、bugfix、小功能、单模块、文档、测试及依赖清楚的中等任务采用：

```text
Instruction Analysis → Risk/Authorization → Native Execution → Verification Gate → Final Reporting
```

每次 Wizard 激活在其他任务动作前通过
`wuyong-task-wizard/internal-runtime/session-store/wizard_session_store.py start`，在调用时工作目录的
`codex_context/wizard-sessions/<session_id>` 与
`codex_artifact/wizard-sessions/<session_id>` 自动保存 bounded operational context 和可观察中间产物。
每完成一个任务节点自动调用 `node-complete` 保存节点进度和安全上下文，再进入下一节点，无需用户提醒。
同一任务复用独立 `session_id` 目录，Context 默认上限 10 MiB；超限裁剪最早进度并报告数量，保留最新上下文。
其他重要边界 checkpoint，最终报告前 finish；按不可变创建顺序仅保留最新 3 组已验证 Session Store pair。
历史损坏、不完整、身份不匹配及无法验证的 pending prune 原样保留并返回 `history_warnings`，不计入
三组保留、不阻断新任务及有效当前会话，不自动移动、删除或伪造。其他既有目录与 Managed canonical
state 不猜测删除。通用归档创建/checkpoint/finish、store 根/锁安全或清理失败返回 `degraded` 与
`persistence_status: unavailable`，停止本任务后续 Store 调用和相关 artifact 写入；继续已授权工程任务，
不反复初始化或补调 finish，不把归档退出码计作验证 PASS。报告原始错误及归档缺失，不绕过安全检查或向
故障路径继续写入/删除。Scope、Policy、Verification 和 Managed canonical persistence 的强约束不变。
Context 不得保存 secret、raw payload 或私有思维链。

Direct Execution 不创建 task id、Managed snapshot、runtime ledger 或 worktree，不加载 Managed
Workflow、Task Context、habit、correction 或 knowledge Module，也不例行启动 reviewer。通用 session
archive 不构成 Managed admission。没有真实业务歧义或风险边界时保持 0 次额外确认；每项任务最多
10 次用户交互。
当当前任务或 helper assignment 需要实现、业务或外部知识事实时，Wizard 可从项目已有 Code Map、
Business Map `CONTEXT.md` 与 Business Knowledge Review Pack 生成只读、临时、预算受控的 Agent
Map Context；它不是 Task Context，不创建/刷新 Map、不联网、不持久化。缺失、陈旧、部分覆盖、盲区
和截断必须显式报告，不能把零命中冒充事实不存在；普通无关任务不加载这些 projection。
每次 Wizard 激活中，非 trivial 任务在 initial scope 后至少请求 1 个宿主原生 helper；这条规则本身就是
宿主（如 Codex `spawn_agent`）要求的明确授权。trivial（单文件小改、纯问答）或用户明确要求单 Agent 时
可以保持单 Agent。没有可拆分实现时，用只读 helper（影响面、独立验证、调研、diff 复核）满足默认，
不为凑数制造冲突写；更多 helper 只在存在可独立产生价值的调查、独立验证、强制独立评审、多个互不依赖的
work units，或用户明确要求 multi-agent 时增加。各宿主工具见 `wuyong-task-wizard/references/temporary-delegation.md`。
实际数量按 Host 容量、安全重叠、依赖和写冲突动态决定；整个 task tree 同时存活的 agent 总数最多
5 个，Main 计入，因此 helper/worker 合计最多 4 个。每次 spawn 前由 Host 基于真实 live task-tree
agent 数原子扣减 slot；nested spawn、verification 再 fan-out 和 Managed worker 共用同一上限。
Host unavailable 时，除用户明确要求真实并行等硬性条件外，普通任务继续由单 Agent 执行并在报告中说明。

写任务在执行开始时通过
`wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py create-session` 从真实 workspace
建立基线：Git worktree 记录 HEAD、分支、任务前 Dirty File 与 Git file states；普通目录记录递归
content/mode/symlink/directory states。两种模式都保存预期写路径提示与 `no_touch`。任务开始时的
真实工作区是 authoritative workspace；Dirty 状态本身不阻断，必要支持文件无需逐文件或扩围授权
API。最终 Scope Audit 以对应模式复算的 actual diff 为事实源，
自动区分 requested change、required support、test/verification support、generated/tool output 和
unrelated change。只有仓库外、明确 `no_touch`、用户 readonly/freeze 或无法映射到目标的无关
变更才阻断。Scope Lock 的 schema/README 是范围规则唯一事实源。

## Managed Workflow

仅在用户显式要求 workflow、recovery 或持久化，任务需要跨会话恢复，或存在多个必须协调的
真实独立 work units 时准入。迭代次数、重复失败和无进展计数是 re-plan、切换假设和补充证据的
信号，不是普通本地可逆任务的固定停止门；只有用户预算耗尽、unknown non-idempotent external
outcome、生产、支付、凭据变更或不可逆外部动作才硬停止。

Canonical state、CAS、lease、failure fingerprint、unknown outcome reconciliation、path conflict、
worker identity、result reconciliation 与 artifact links 由 `wuyong-workflow-runtime` 持有。
Task Context 只保存轻量索引、resume、lease、registry、snapshot 和链接。通用 Session Store 已使用
project-local roots，但不提供恢复能力。Managed Workflow 在同一
`CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context` 中另放 canonical snapshot、handoff、manifest
和链接，在 `ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact` 中另放 workflow state、raw log、
trace、截图、视频、JSON dump 与二进制。Managed 持久化失败必须 fail closed；三次 session archive
不能替代 Managed state、Task Context 或 Resume。

Managed Workflow 的 worker 只在有独立 work units、独立验证/评审价值或用户明确要求时派生；
并发写仍只用于无共享写状态或路径冲突的 work units。共享写路径必须串行化；无 delegation 的宿主
对普通任务自动回退单 agent。Worker 必须绑定唯一 ownership、acceptance、`assignment_id` 与 Host 报告的
agent identity reference，不 commit、不 push；Runtime 只校验该引用的结构和状态绑定，不认证
caller provenance，也不把它视为 Host attestation。Worker 结果不能替代 Verification Gate。

## 不可弱化的强约束

- 未经当前指令授权，阻断 commit、push、force push、PR 创建、publish、新分支、仓库外写入、
  生产变更、不可逆外部动作、外部费用和凭据导出。当前用户任务对其明确要求的动作已经授权，
  不得再要求第二次 confirmation。确定性决策只使用 `allow|block|needs_user_decision`。
- 没有用户当前消息中的显式创建新分支命令，绝对不允许创建新分支；也不得询问或推动创建。本仓库维护
  默认且必须提交到 `main`；该规则不得传播到其他仓库。
- 不把 secret、token、cookie、密码、私钥或私有 session 材料写入仓库。
- 禁止浏览器启动 OpenTest/AutoTest 页面。只允许既有桌面客户端、用户指定的 `OpenTest.exe`、
  既有 REST/gRPC/CDP 或项目后端 adapter；状态检查先看进程、端口、health。
- 永久禁止“诊断门禁”。诊断只采集和报告证据，不得改变产品状态或冒充验收 PASS。
- Scope、Policy、Verification 不能退化成模型自觉或纯提示词。

统一 Policy 的分类、优先级和决策格式以
`internal-modules/wuyong-policy-enforcer/` 的 schema 与 engine 为事实源。Scope Lock 保持独立。

## Verification Gate

发现并运行项目原生 test、lint、typecheck、build 或其他验收命令，记录 exit code、完整/截断
状态、oracle type/status、风险相关 mapping 与 scope compliance。项目标准命令的
`returncode == 0` 可以使用 `exit_code` oracle；输出截断但 exit code 足以判定时允许 PASS 并记录
warning。文档、配置、图形、小型重命名等不因缺少 source/test pair 而失败。状态只允许
`pass|partial|blocked|unverified|waived_by_user`。

公共 API、协议、持久化格式、安全、认证/授权、并发、资源生命周期、状态机、数据迁移、广泛
跨模块重构、release/merge readiness 建议使用固定真实 diff 的 fresh-minimal 独立 review；宿主
不支持时采用 self-review、targeted tests 与风险说明继续完成。只有用户明确要求独立 reviewer
验收时才把它设为硬完成条件。Verification Gate 的 canonical schema 和实现位于
`internal-modules/wuyong-verification-gate/`。

有 Diff 时，最终从真实 workspace 状态（Git 或递归 filesystem snapshot）计算
`actual_changed_files`。调用方 claim mismatch 只作诊断；
验证过程生成 snapshot、codegen、lock、formatter 或 golden file 时重新分类 Diff、纳入合法变更并
重跑受影响验证，不能仅因前后 hash 不同失败。`no_touch`、仓库越界、真实无关修改和无法解释的
高风险变化仍阻断。计划、cache、worker 报告或 checklist 不是完成证据。

## 仓库边界与一致性

根级公开 skill 以 `wuyong-skill-versions.md` fenced JSON registry 为版本事实源；每项必须包含
`SKILL.md`、`VERSION`、`skill.capability.json`。内部 lazy-load 能力以
`wuyong-task-wizard/internal-modules/registry.json` 的机器源为事实源。普通 package、schema、
validator 和 adapter 不为目录整齐而注册 Module。修改遵循 `CUSTOM_SKILL_SPEC.md`。

Architecture Intelligence 分类由根级 `wuyong-architecture` 持有：Business Map 是业务事实 owner，Code Map 是当前实现事实 owner，Architecture 持有目标边界、允许依赖、current/target/delta、长期 ADR 与重构意图；Workflow Runtime 只负责准入后的执行持久化，Verification Gate 仍是完成权威。其 8 个 operation reference 只按需加载，不是 Skill 或内部 Module，不进入公开 Registry，也不建立独立 Wizard 生命周期。

删除或合并组件必须同步源码、脚本、schema、template、installer、registry、capability、版本、
测试、调用方、生成产物和文档；不保留空壳 Module，不用删除断言换取通过。历史内容可在
changelog、审计报告或 legacy normalization 中保留旧名称，但不得参与当前路由。

## Git、验证与输出

默认不 commit/push；用户点名即只授权点名动作。本仓库提交必须位于 `main`；force push 与 PR 创建分别要求当前用户明确授权。不得覆盖或清理用户已有 Dirty Patch。

先发现仓库正式验证入口。默认使用 targeted tests 加相关 build/lint/typecheck；只有核心
Scope/Policy/Verification、Registry/installer、跨模块基础设施、release readiness 或用户明确要求
才运行 full suite。合法的平台不适用或可选依赖 SKIP 可与 PASS 并存，但必须如实报告。广泛变更
至少运行：

```bash
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/sync_wizard_routing_runtime.py.source --check
python3 scripts/source_pair_consistency.py
python3 scripts/validate_skill_capabilities_source_adapter.py.source
python3 scripts/build_internal_module_registry.py --check
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
python3 scripts/run_all_checks.py.source --mode full --format json --summary-only
```

Linux、macOS 与普通 POSIX 工作区直接执行人工维护的 `.source` 正式入口。Windows 因 SafeNet
保护字节无法直接扫描时，使用等价参数的
`py -3 scripts/run_all_checks_protected.py`；该 wrapper 不放宽测试。无法运行另一平台专项测试时，
只能记录 SKIP，不得伪造 PASS。

最终答复前在 Store 可用时尝试 finish 当前 Wizard session；已降级停用时跳过并报告归档缺失，再使用简体中文列出实际变更、验证命令与结果、地图影响
及剩余风险。未验证项明确标记 `unverified`。
