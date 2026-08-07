# 业务功能地图

本地图回答 Mouse Skill 当前帮助用户完成什么，以及哪些边界不能被目录缩减削弱。实现细节以
Registry、源码、schema 和测试为准。

## 用户与目标

主要用户是希望强 Agent 编码模型在真实工程中直接完成任务，同时得到可复算范围、安全、
验证、恢复和知识证据的个人开发者。目标是降低上下文加载、route 判断、同步维护与执行流程
成本，而不是用 Skill 教模型如何思考。

非目标：弱模型教程、固定角色/cohort、普通计划/切片/Review 方法、每任务持久化、公开 route
菜单、自动知识沉淀、PR 创建或任何 force push。

## 公开能力（5）

| ID | 用户能力 | 公开入口 | 默认加载 |
| --- | --- | --- | --- |
| `F01` | 直接完成普通工程任务 | `wuyong-task-wizard` | Wizard 最小入口 |
| `F02` | 恢复当前工程已持久化任务 | `wuyong-task-resume` | 仅显式恢复 |
| `F03` | 建立/查询可复算代码地图 | `wuyong-code-map` | 仅领域意图 |
| `F04` | 治理业务知识、外部资料和前端业务语义 | `wuyong-business-map` | 仅领域意图 |
| `F05` | 运行可恢复的 Managed Workflow | `wuyong-workflow-runtime` | admission 后 |

Wizard 是唯一任务生命周期入口。Code Map、Business Map、Workflow Runtime 仅因 Codex 领域
触发可靠性保持 discoverable，不构成用户菜单。旧 habit/loop/check-version 名称只无状态
归一化到当前 Wizard 能力，不安装或加载旧 Skill。

## 内部支撑能力

| ID | 能力 | 用户价值 | 关键边界 |
| --- | --- | --- | --- |
| `I01` | Scope Lock | Dirty Patch、路径、no-touch 与真实 diff 保护 | 晚扩围先做单目标写前证明；最终验收仍全仓复算 |
| `I02` | Policy Enforcer | 高风险动作在执行前允许/阻断/询问 | serialized request 不可自授权；host context 绑定 instruction digest，destructive shell 另绑定 exact target/scope；不替代 Scope/Verification |
| `I03` | Verification Gate | 可证明的 test/oracle/scope/Acceptance completion | 唯一完成权限；PASS 需要 Host route admission，高风险 Review 另需 Host registry provenance |
| `I04` | Task Context | snapshot、CAS、lease、resume、跨平台安全存储 | 仅 admitted Managed |
| `I05` | Artifact Provenance | artifact integrity、trace、claim/source 与 proposal | Direct 默认不加载 |
| `I06` | Chrome Access | 当前登录态浏览器的 credential-sensitive adapter | 显式授权、域边界 |
| `I07` | Diagram Designer | renderer、validator、patcher | 真实图形 artifact |
| `I08` | Task Init | 显式项目 initialize/refresh/validate | 不授予未来写权限 |
| `I09` | Skill Maintenance | Registry/capability/version 与外置 Git relation | 不自动升级/发布 |
| `I10` | Internal runtime packages | foundation、execution adapter、decision/test/verification helpers | 不可路由、不对用户可见 |

其中 I01 和 I10 是非注册 package；I02–I09 对应 8 个注册内部 Module。

## 关键用户场景

### 普通任务

用户给出目标后，Wizard 建立最小写入边界，模型原生执行，Verification Gate 依据真实命令和
diff 收口。没有 route 选择、完整计划、task id、context/artifact、knowledge 写入或 reviewer
cohort。目标开销：startup references 0、runtime modules 0、runtime artifacts 0。

### 高风险写入

Scope Lock 保护任务前 Dirty Patch、expected paths/roots、`no_touch` 和 actual diff；Policy
处理 shell/git/browser/credential/production/irreversible/publish；Verification 将 Changed
File 映射 Acceptance。任何一层失败都不能由模型自报或另一层通过掩盖。
大型 Dirty worktree 的 late expansion 不再为每个目标重复散列所有无关文件，但最终 Scope
audit 仍使用全仓真实 Diff，因此性能优化不降低 Dirty Patch、rename、ignored 或 no-touch 门禁。
Policy 的 file/root CLI 不接受调用方自报的授权字段；宿主核验当前 user message 后，只能通过
进程内 `AuthorizationContext` 传递动作级授权并把 instruction digest 带入 decision evidence。
destructive shell 还要求 command/request/Host target 集合精确相等并全部位于 Host scope；
broad/unknown/mismatch 或缺绑定固定 block，未授权的可判定 scoped destructive 才返回
`needs_user_decision`，即便 exact-bound allow 也不标为 `safe_command`。
Verification PASS 还需要绑定 route/policy/triggers/instruction/normalization、repository/task/
scope/session 与完整 contract digest 的一次性 host-only admission；纯 JSON CLI、序列化降级字段、
跨上下文 replay 或重复使用只能得到 fail-closed 结果。
旧 command guard、普通 reviewer 与独立 review 报告 facade 已移除；Policy 是唯一动作授权判定，
Verification Gate 是唯一完成判定，底层 helper 不形成重复控制层。

### Managed Workflow 与恢复

显式或确需跨会话/有界恢复/独立 work units 的任务，admission 后才创建 project-local
snapshot 与 artifact。Runtime 保留 CAS、lease/path conflict、failure fingerprint、unknown
outcome reconciliation、worker identity、artifact links 和 10/3/2 recovery limits。
内部执行只由 `workflow_orchestrator.py` 与 `autonomous_loop.py` 的 canonical admission/state
合同推进；state 更新使用兼容旧版本且有界等待的安全锁，仓库路径和 result intake fail closed，
`partial` 只能由同一 worker identity 推进到最终结果，terminal result 不可重开或覆盖。旧
dispatcher 第二 CLI 已删除，HMAC、预算、deadline、state seal 与验证保障不变。
Resume 只读校验 canonical snapshot 并回到 Wizard，不建立第二套状态机。

### 代码与业务地图

Code Map 保留源码/route/component/dependency/test candidate 和影响图谱；前端 page/component
要求非空 evidence refs 与闭包引用。Business Map 保留页面、控件、业务语义、导航路径、结构化
manual testcase mapping、source quality、claim/source、adoption、review-required 与 no-vendor；
外部资料 intake 归 Business Map 并复用 canonical source/claim linter。空 claims、类型绕过、
review-required adoption 与 vendor token 变体均 fail closed；静态候选和未经证实的 claim 明确
标为未验证。两者只由显式调用或领域复合触发词 lazy-load，普通 Direct 不加载。

### Artifact、Knowledge 与 Correction

raw logs、trace、截图、录屏、JSON 和二进制进入 Artifact；Context 只保存摘要、manifest、
handoff 和 links。anchored read 将路径、对象/祖先 identity、size 与 SHA-256 绑定，claim 的
`evidence_refs` 和 knowledge 的 `source_links` 必须闭包到同一 manifest digest；真实 bytes secret
scan 不能被调用方自报绕过。仓库当前没有 restricted adapter，因此 restricted evidence 固定
fail closed。稳定知识先以带 material rationale 的 proposal 表达，区分
`verified|assumption|not_knowledge` 并保留来源与 residual risk。Correction 只在显式纠错、
重复错误、稳定项目 gotcha 或用户要求时 proposal；不对每个失败反思或自动写长期规则。

### 外部与宿主能力

Chrome Access 只在授权 URL/domain 内连接允许的当前会话，credential 原文不进入仓库或
evidence。内部 execution adapter 对命令做参数级限制、timeout、截断、process identity、
artifact 捕获、unknown outcome 与 redaction。宿主无 delegation 时自动单 Agent，不阻断。

## 业务对象

| 对象 | 所有者 | 说明 |
| --- | --- | --- |
| Scope Session | Scope Lock | HEAD、Dirty Patch、路径授权、scope contract、actual diff |
| Policy Decision | Policy Enforcer | action taxonomy 与确定性三态结果 |
| Verification Evidence | Verification Gate | command/oracle/output/acceptance/scope/review provenance |
| Current Snapshot | Task Context | project-local 单快照、revision/digest CAS |
| Workflow State | Workflow Runtime | work units、recovery、reconciliation、ownership |
| Artifact Manifest | Artifact Provenance | 安全路径、anchored identity、hash、size、secret scan 与 evidence/source digest links |
| Code Graph | Code Map | 节点、边、证据、置信度、影响/行为查询 |
| Business Knowledge | Business Map | source、claim、ontology、adoption、gap |
| Legacy Normalization | Wizard | telemetry-free alias 到 preference/modifier 的无状态转换 |

## 成功与失败边界

成功需要 Acceptance、真实命令与 oracle、Changed File mapping、scope compliance 全部支持。
状态只能是 `pass|partial|blocked|unverified|waived_by_user`；waiver、worker 报告、缓存、计划或
exit 0 无 oracle 都不能冒充 pass。

安全能力不可因模型增强删除：Dirty Patch、no-touch、权限门禁、credential/production/
irreversible/publish 边界、CAS、lease、failure fingerprint、unknown outcome、artifact
integrity 和 source/claim provenance 均必须由确定性实现或外部 adapter 支撑。

## 当前验证缺口

- 当前 Windows 主机可运行 Windows snapshot 与静态 fixture；POSIX 专项行为需由 Linux/macOS
  环境实际执行，不能把 Windows 上的 skip 写成 pass。
- 浏览器、生产系统和 credential-sensitive 外部动作仍依赖真实宿主授权与可用 adapter。
- restricted evidence 当前没有平台 adapter，Artifact Provenance 会 fail closed，而不是把 SKIP 或调用方自报 redaction 写成 PASS。
- 静态代码/业务图谱证明结构和 provenance，不自动证明运行时业务行为。

## 更新触发器

公开入口、discoverable 数量、用户场景、内部能力边界、成功/失败状态、持久化与恢复语义、
Code/Business Map 归属、外部适配或重要验证缺口变化时，同一提交更新本文件和 CHANGELOG。
