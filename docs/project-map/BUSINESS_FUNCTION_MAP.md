# 业务功能地图

本地图从用户价值和业务行为角度描述 Mouse Skill。这里的“业务”是个人 Codex 能力治理与
工程执行，不是商业销售承诺。静态源码只能证明能力实现存在，不能自动证明所有运行环境和
外部集成均已验证。

## 产品定位

```yaml
product: Mouse Skill
owner_model: 吴勇个人自维护
primary_users:
  - 使用 Codex 完成工程任务的维护者
  - 读取和维护本仓库的 AI agent
primary_value:
  - 用唯一任务入口完成安全、可验证的工程执行
  - 治理可安装的 wuyong-* 领域能力
  - 为复杂任务提供按需恢复、证据和运行支撑
public_entry: wuyong-task-wizard
non_goal:
  - 固定菜单式弱模型工作流
  - 第三方 Skill 源码仓库
  - 自动获得生产、凭据或 Git 发布权限
```

置信度：`已验证`。证据：`E-ENTRY`、`E-SKILL-REGISTRY`。

## 能力总览

| ID | 用户目标 | 公开入口/触发方式 | 实现支撑 | 主要输出 | 状态/证据 |
| --- | --- | --- | --- | --- | --- |
| `F01` | 直接描述任意工程任务并获得结果 | `$wuyong-task-wizard <task>` | Wizard 六职责、route engine | 修改、分析或报告及真实验证结果 | 已验证：`E-WIZARD` |
| `F02` | 低流程成本完成普通任务 | Wizard 默认 Direct Execution | Scope Lock、原生执行、Verification | 最小范围修改和简短收口 | 已验证：`E-WIZARD`、`E-SCOPE` |
| `F03` | 长任务在 admission 后可安全持久化、恢复和有界重试 | 显式 workflow/loop/resume；`$wuyong-task-resume [<task_id>]` 是唯一恢复别名 | `wuyong-task-resume`、`wuyong-workflow-runtime`、internal Task Context、Runtime Foundation | 唯一 current snapshot、artifact links、work unit 状态、最终证据 | POSIX 合同已验证；Windows 安全 adapter 已验证；其他宿主 fail closed |
| `F04` | 防止 AI 顺手扩围或破坏 Dirty Patch | 所有写任务自动进入 | Scope Session、authorize、audit-diff | 可复算的范围判定和 Diff 指纹 | 已验证：`E-SCOPE` |
| `F05` | 用真实命令而非 AI 自评判定完成 | 所有任务收口 | Test Evidence、Verification Gate、Change Impact Review | `pass/partial/blocked/unverified/waived_by_user` | 已验证：`E-VERIFY` |
| `F06` | 创建、维护、安装和校验个人 Skill | registry + install + validation | 8 个根级 Skill、跨平台 installer、capability metadata | 可发现 Skill、版本一致性、安装结果 | 已验证：`E-SKILL-REGISTRY`、`E-INSTALL` |
| `F07` | 建立代码图谱并查询影响/行为 | `wuyong-code-map` | scan/extract/graph/review/query 脚本 | 图谱、影响查询、置信度和证据缺口 | 已验证实现存在：`E-CODE-MAP` |
| `F08` | 治理业务知识、来源、claim 和验证缺口 | `wuyong-business-map` | source/claim/ontology/graph validator | 可追溯业务知识与缺口 | 已验证实现存在：`E-BUSINESS-MAP` |
| `F09` | 只读判断外置能力与上游版本关系 | `wuyong-check-version` | Git relation 检查 | equal/ahead/behind/diverged 报告 | 已验证：`E-SKILL-REGISTRY`、组件测试 |
| `F10` | 表达高并行偏好但只并发真实独立工作 | `wuyong-habit-ultra` | Wizard 归一化、work unit ownership | parallel-independent preference 或单 Agent 回退 | 已验证合同 |
| `F11` | 让任务在 bounded loop 中推进 | `wuyong-loop-task` | Wizard + Workflow Runtime v2 | 有界恢复、失败熔断、最终 Gate | 已验证合同 |
| `F12` | 在本机查看 Codex 状态并管理 task queue metadata | CodexMgr CLI/loopback UI | FastAPI、SQLite、React/Vite | 本地 Dashboard，创建、取消和重新排队 task metadata | 已验证静态实现；本次未运行 smoke |
| `F13` | 管理第三方能力采用而不污染本仓源码 | external reference intake | `external-projects/`、audit、no-vendor rules | source card、claim/adoption decision | 已验证：`E-EXTERNAL` |
| `F14` | 跨 macOS/Linux/Windows 安装当前 registry Skill | 根 `install.*` | 平台 installer、各 Skill installer | 用户级或 profile-local 安装 | 已验证：`E-INSTALL` |
| `F15` | 长期保持工程结构、逻辑和业务地图同步 | `AGENTS.md` 地图维护合同 | `docs/project-map/`、Scope Lock、Change Impact Review | 三张当前地图和逐次变更记录 | 已验证：本目录与 `AGENTS.md` |
| `F16` | 为已有或新建工程初始化、刷新或检查 Agent 开发资料 | `$wuyong-task-wizard <task>` 内部 `project-init` route | internal `wuyong-task-init`、`wuyong-code-map`、`wuyong-business-map` | 项目画像、scope policy、命令/验证配置、freshness，以及获独立授权的地图/知识资料 | 已验证合同：`E-WIZARD`、`E-MODULE-REGISTRY` |
| `F17` | 只在必须由用户决定时暂停，普通任务保持零交互 | Wizard Instruction Analysis | internal Decision Gate、工程事实预检、10 次硬上限 | 自动解决记录或一个单维度关键问题；第 11 次确定性阻断 | 已验证实现与自测：`E-WIZARD`、`E-TEST` |
| `F18` | 防止 Agent 推动新分支或创建 PR | Wizard Git/发布红线 | Decision Gate、Route Engine、Policy Enforcer | 仅当前用户显式指令可授权新分支；相关询问拒绝；PR 创建永久阻断 | 已验证实现与自测：`E-WIZARD`、`E-TEST` |
| `F18` | 防止“做对了技术但偏离原任务” | 所有有 Diff 的任务收口；高风险/发布使用独立上下文 | Task / Scope Compliance Review + 全局系统风险 Review | 独立合规结论、finding 或 `INCONCLUSIVE` | 已验证实现与 fixture：`E-VERIFY`、`E-TEST` |

## 业务对象

| 对象 | 含义 | 关键关系 | 事实源 |
| --- | --- | --- | --- |
| `Repository` | Mouse Skill 源仓库 | 包含 Skill、Module、脚本、测试和地图 | Git、`README.md` |
| `DiscoverableSkill` | Codex 可发现、可安装的根级 `wuyong-*` | 登记于 Skill Registry；由 installer 部署 | `wuyong-skill-versions.md` |
| `InternalModule` | Wizard 按 route/phase 懒加载的内部能力 | 属于 Wizard；不公开 discoverable | internal module registry |
| `Task` | 用户希望 AI 完成的目标 | 进入 Wizard；产生 Acceptance 和结果 | 用户请求、Wizard |
| `ScopeSession` | 写任务的临时授权和 Git 基线 | 约束 Changed File；供 Verification 使用 | Scope Lock runtime |
| `DecisionSession` | 首次真正关键问题后的脱敏临时状态 | 去重、计数、resolved 摘要；Direct 时位于仓库外 | Decision Gate runtime |
| `ScopeContract` | 目标、主要产物、Acceptance、范围/非目标、约束、假设和决定摘要 | Hash 绑定 Scope Session 与 Verification | Scope Lock runtime |
| `WorkUnit` | Managed Workflow 中可独立执行的工作单元 | 有 ownership、依赖、assignment identity | Workflow Runtime |
| `Evidence` | 测试、日志、trace、静态扫描或人工确认 | 支撑 claim、review 和 Verification | tests、ARTIFACT_ROOT、source |
| `VerificationDecision` | 对 Acceptance 的最终证据判定 | 控制 Final Reporting 和发布 | Verification Gate |
| `CapabilityMetadata` | Skill/Module 的路由、风险和工具描述 | 生成 registry 索引 | `*.capability.json` |
| `Installation` | Skill 源码到用户可见根的 link/copy | 消费 Skill Registry | installer |
| `ExternalCapability` | 本仓之外的 Skill、工具或项目 | 只保存来源与采用结论，不 vendor | external registries/audits |
| `RuntimeContext` | 长任务摘要、resume、manifest、links | 指向 raw artifact，不替代源码 | CONTEXT_ROOT |
| `CurrentSnapshot` | admitted Managed task 的唯一当前恢复状态 | 位于 task namespace 的 `snapshot/current-context.md`；新写 v4，v3 只读且仅可 bound CAS 迁移；POSIX/Windows 使用平台原生 fail-closed 安全存储 | internal Task Context |
| `CheckpointAdmission` | 把 Wizard route/admission 与持久化身份相连的 v1 envelope | 绑定 project/root/task/route/slice/intent/decision；driver 从 canonical state/admission 自动物化 workflow binding v1，再绑定 workflow/run/state | Workflow Runtime、checkpoint driver |
| `ManagedCheckpointAuthorization` | driver v3 自动物化并校验完整 binding 后的 snapshot 写 API 回执 | `--workflow-binding` 仅作可选 exact 审计；回执不可序列化/持久化并绑定完整 identity，仅防普通误用，不是同进程 tamper-resistant capability | checkpoint driver |
| `WorkflowState` | Managed Workflow 的 canonical raw state | canonical path、bytes digest 与顶层 workflow/run/slice 经 binding/admission/snapshot/receipt 链校验 | Workflow Runtime、Task Context |
| `ProjectInitArtifact` | 项目级 Agent 开发资料与新鲜度记录 | 五个基础配置；可引用获独立授权的 code-map / business-map / `AGENTS.md` 受管理区域 | internal `wuyong-task-init`；只提供 evidence/建议，不授予写权限 |
| `ProjectMap` | 当前工程的结构/逻辑/业务投影 | 每次变更必须审查并记录 | `docs/project-map/` |

置信度：`已验证`。证据：`E-WIZARD`、`E-SKILL-REGISTRY`、`E-MODULE-REGISTRY`、
`E-CAPABILITY`。

## 核心业务场景

### B01：完成普通工程修改

```text
维护者描述目标
  → Wizard 解析目标、Acceptance 与 out_of_scope
  → 先查工程事实；明显安全占优方案自动采用
  → 仅真正业务/范围/高风险决定才询问（最多 10 次）
  → Scope Lock 绑定写入范围和 Dirty 基线
  → 初始范围内旧 ignored 产物若被重写，须由用户确认当前完整内容并绑定精确指纹
  → 原生 Agent 调查并最小修改
  → Task/Scope 合规 + 系统风险 + 地图影响审查与同步
  → 最终 Scope Audit 和风险匹配验证
  → 若已授权则 commit/push
  → 返回真实修改、验证、发布结果和剩余风险
```

用户价值：低流程开销，同时防止扩围和“口头完成”；构建产物可在明确内容确认后收口，
但 ignored 配置、范围外文件和 `no_touch` 不会被同类目录规则静默放行。

置信度：`已验证`。证据：`E-WIZARD`、`E-SCOPE`、`E-VERIFY`。

### B02：完成复杂、可恢复任务

```text
维护者显式要求 workflow/loop/resume
  → Workflow Admission
      → control-only：成功 no-op，零持久化
      → blocked|route-not-ok：失败，零持久化
      → contract-required|full-runtime 且边界可写：继续
  → 建立 runtime contract
  → bridge 生成 checkpoint admission v1
  → driver v3 从 canonical state/admission 自动物化 workflow binding v1
  → 可选 --workflow-binding 只作 exact 一致性审计
  → driver 验证后生成内部 ManagedCheckpointAuthorization
  → save_snapshot 复验 receipt 与 v4 全部 identity binding
  → 在 task namespace 的 snapshot/ 中 exclusive create 唯一 v4 current-context.md
  → 后续 checkpoint 以 revision + 完整 Markdown digest CAS 原子替换
  → 每次 resume/list/validate 重开并复验 canonical workflow-state.json
  → 分解真实 work units 与 ownership
  → 有界执行、恢复、失败指纹和未知结果对账
  → 聚合证据和本任务 actual_changed_files
  → 有任务 Diff：执行 Change Impact Review；Mouse Skill 本仓同步工程地图和 CHANGELOG
  → 最终 Verification Gate：非 pass 直接报告，pass 才可按授权发布
  → Final Reporting 汇总执行、验证和发布结果
```

用户价值：任务可跨阶段/会话恢复，同时不让运行时状态替代最终证据。
该场景的收口语义与主生命周期一致，不建立旁路 Verification 或发布路径。
普通 Direct Execution 不加载 Task Context、不创建项目快照；route 名称本身也不产生
持久化授权。raw evidence 只通过 cleaned links 从 snapshot 指向 `ARTIFACT_ROOT`。
CLI/低层 direct save 无权生成或输入 receipt；Direct/control-only 零 receipt、成功
no-op。snapshot/state 每次通过平台安全存储 adapter 从已验证父目录重开：POSIX 使用
`O_NONBLOCK|O_NOFOLLOW` anchored descriptor，Windows 使用 verified-parent handle
并拒绝 reparse point；读取前后复验类型与身份；
workflow state 另执行 16 MiB 上限、SHA-256 重算，并通过
binding/admission/snapshot/receipt 链阻断跨 project/task/route/slice/workflow/run/state
namespace replay。v3 snapshot 仅只读兼容；后续写必须以新的 bound receipt +
revision/full-digest CAS 迁移为 v4。无密钥 SHA-256 不是签名/HMAC，也没有
nonce/freshness；同一 exact binding replay 或外部真实性需要 CAS/可信 attestation 等
额外边界。workflow binding 由 driver 自动物化，`--workflow-binding` 只允许作为可选
exact 一致性审计输入，不把拼装责任交给生产调用方。receipt 也只是 fail-closed API
discipline；任意同进程 Python
introspection / `object.__setattr__` 属信任边界内并可能绕过封装。完成态要求 runtime
`closed_done` / `done` 与
snapshot status、Validation Gate、pending、blockers、acceptance matrix 双重 authority
同时满足。

置信度：`已验证合同`；真实并行、worktree 和宿主 delegation 依运行环境。

### B03：维护并安装个人 Skill

```text
新增或修改 wuyong-* 能力
  → 同步 SKILL.md / VERSION / capability / registry
  → 运行 skill、版本、capability、route 和 trigger 校验
  → 根 installer 从 registry 发现 Skill
  → 安装到用户 root
  → current-install 校验
```

用户价值：Skill 源码、版本、发现、安装和能力索引保持一致。

置信度：`已验证`。证据：`E-SKILL-REGISTRY`、`E-CAPABILITY`、`E-INSTALL`。

### B04：评估代码变更影响

```text
授权项目与路径
  → 静态扫描/结构提取
  → 构建带 evidence/confidence 的候选图
  → freshness 和 graph review
  → deterministic impact / behavior query
  → 把测试候选和缺口交给 Change Impact / Verification
```

用户价值：跨层依赖和业务行为影响可复算，并明确事实、候选和缺口。

置信度：`已验证实现存在`；真实项目结论必须由对应项目证据验证。

### B05：治理业务知识

```text
指定知识库 root 和边界
  → source registry
  → claim-source review
  → ontology/page
  → graph build/validate
  → verification gaps
  → 受 usage scope 控制的输出
```

用户价值：业务陈述能追溯来源，静态代码、业务确认和运行验证不会混为一谈。

置信度：`已验证实现存在`；具体业务 claim 取决于目标知识库证据。

### B06：本地观察 Codex 工作

```text
Codex 进程写入 metadata
  → CodexMgr SQLite
  → loopback API
  → 本地 Dashboard 展示 process/queue/progress/result
  → 用户可创建、取消或重新排队 task metadata
```

用户价值：集中查看本机执行 metadata 并管理任务队列状态，而不把 metadata 操作或队列项
变成工程执行授权。

置信度：`可能`（静态实现和合同完整，本次未运行服务或前端 smoke）。证据：
`E-CODEX-MGR`。

### B07：初始化或刷新项目级 Agent 开发资料

```text
维护者描述 initialize / refresh / validate 目标
  → Wizard 内部选择 project-init route
  → wuyong-task-init 检测已有或新建工程，并裁剪 no-touch/unreadable 路径
  → initialize：在项目写入授权后生成五个基础配置
  → refresh：按目标和独立授权刷新画像、命令/验证、code-map 或 business-map
  → validate：只读检查结构、引用、新鲜度、scope policy 和 Agent 说明
  → Scope Audit + Verification Gate
```

用户价值：把项目画像、范围建议、可执行命令、验证方式和背景知识组织为可刷新、可检查的
项目级资料，同时不让这些静态材料变成写入授权。代码地图复用 `wuyong-code-map` 的格式与
可信度规则，业务知识复用 `wuyong-business-map` 的 source/claim/ontology/graph/gap
治理；两类写入以及 `AGENTS.md` 受管理区域都需要各自授权。该场景不修改产品源码，也不
自动安装依赖、初始化 Git、创建分支、commit、push、PR 或发布。

初始化模块只从 Business Map 权威模板和枚举派生 proposal；不会创建平行 governance
格式。仅有 provider 的 `passed` 字样不足以声明 ready，空图谱、空 source/claim/node、
review-required gap、过期 revision 或伪造 `verified` 字段都会保持 partial/stale 或被
strict validation 拒绝。`AGENTS.md` 只管理标记区，用户内容不进入模块 ownership。
项目画像引用已有统一术语和重要决策入口：Business Map 状态沿用其治理结论；已有
`CONTEXT.md`、`domain-glossary.md`、glossary 或领域说明时，以
`role=authoritative_input/authoritySource=user_maintained_domain_doc` 引用；有效
Business Map 使用 `role=projection/authoritySource=business_map`，静态候选只能是
proposal/unverified，无来源为 `none/not_found`。模块只索引已有完整 Decision
Record，不完整候选为 `review_required`；改变成本高、背景难理解且存在真实方案取舍的
三条件只产生创建建议，不自动写 ADR。五个基础产物不增加；`AGENTS.md` 受管理区外的
BOM、换行和原始字节保持不变。
自定义业务知识根不得落入源码、测试、构建、生成、敏感或 no-touch/unreadable 路径；
现有输入若含 symlink component，会在任何读取、摘要或 provider 调用之前 fail closed。

置信度：`已验证合同和实现回归`；具体项目背景、命令和领域结论仍取决于目标项目证据。
证据：`E-PROJECT-INIT`、`E-CODE-MAP`、`E-BUSINESS-MAP`、`E-TEST`。

## 能力边界与非能力

| 边界 | 业务含义 |
| --- | --- |
| 唯一公开入口 | 用户不需要选择固定菜单或 internal module；所有任务回到 Wizard |
| 授权不继承 | 写仓库不自动授权凭据、生产、付费服务、commit、push 或 publish |
| 无 force push | 任何任务都不能强推 |
| 新分支不可询问 | 只有用户当前指令显式要求创建新分支时才允许创建；否则禁止创建，也禁止明示、暗示、建议、咨询或询问命名 |
| 不创建 PR | Wizard 永久禁止创建 PR；相关请求直接阻断且不得转化为分支问题；既有 PR 的只读审查不受影响 |
| no-vendor | 第三方源码、prompt、installer、plugin metadata 不进入本仓 |
| Worker 无完成权 | 并发结果、cache、计划、地图和 CodexMgr metadata 都不能替代 Verification |
| 诊断不改变产品状态 | 诊断只采集和报告证据，不能成为产品/构建/启动准入门禁 |
| 项目资料不授权写入 | project profile、scope policy、code-map、business-map 或 freshness 只提供 evidence/建议；当前与未来写入仍需实时 Scope/Policy 授权 |
| 关键问题不是访谈流程 | 普通任务 0 次交互；计数绑定可信任务/仓库身份，漏传 Session ID、换目录或调用方整数不能重置；第 11 次阻断且不复用 workflow iteration |
| 两类 Review 不互相掩盖 | 正式 bundle 固定真实 Diff；全局系统风险与 Task/Scope 合规各自判定，Acceptance 或 hunk 缺同一 Verification/Scope/diff 证据即 `INCONCLUSIVE` |
| OpenTest 浏览器禁用 | OpenTest/AutoTest 相关任务不得通过浏览器启动 OpenTest |
| 证据分层 | static code、runtime、business、hardware、public/internal source 不得互相冒充 |
| 地图非事实源 | 工程地图帮助导航和影响审查，但冲突时回到源码、registry 和测试 |

置信度：`已验证`。证据：`E-ENTRY`、`E-WIZARD`、`E-CODEX-MGR`、`E-EXTERNAL`。

## 验证缺口

| Gap ID | 当前证据 | 缺少的证据 | 风险 | 建议验证 |
| --- | --- | --- | --- | --- |
| `G01` CodexMgr 运行态 | 静态源码、README、selftest 存在 | 本次没有启动 API/UI smoke | 地图不能声称当前服务可运行 | CodexMgr 变更时运行 backend/API/frontend 对应 selftest |
| `G02` 真实宿主 delegation | 合同、adapter 和测试 fixture | 当前宿主是否签发真实 attestation | 不能声称真实并行始终可用 | 在真实宿主执行 delegation integration |
| `G03` 所有 Skill 的真实外部场景 | registry 和组件 selftest | 每个目标工程/外部系统的运行证据 | 静态实现不等于所有环境验证 | 按目标任务运行组件验收，不做全局泛化 |
| `G04` 地图持续同步 | 初始合同和 bootstrap 记录 | 未来提交是否持续遵守 | 地图可能陈旧 | 每次变更强制追加 CHANGELOG，review 时检查 |

这些缺口不阻断当前工程地图 bootstrap，但限制相应 claim 的置信度。

## 业务地图更新触发器

发生以下任一变化时必须更新本文件：

- 新增、删除、重命名公开 Skill、modifier、用户入口或主要用户场景；
- 用户可见输出、成功标准、失败状态或授权边界变化；
- 关键问题判定、用户交互上限或 Task/Scope 合规 Review 变化；
- Skill/Module 的职责变化导致用户能力增减；
- project-init 的 initialize/refresh/validate、领域组合、项目产物或授权边界变化；
- 安装、版本治理、外部能力治理或 CodexMgr 的用户价值/限制变化；
- 新增或关闭重要业务验证缺口；
- 工程定位、主要用户或 non-goal 变化。
