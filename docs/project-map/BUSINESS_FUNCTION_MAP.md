# 业务功能地图

本地图回答 Mouse Skill 当前帮助用户完成什么，以及哪些边界不能被目录缩减削弱。实现细节以
Registry、源码、schema 和测试为准。

## 用户与目标

主要用户是希望强 Agent 编码模型在真实工程中直接完成任务，同时得到可复算范围、安全、
验证、恢复和知识证据的个人开发者。目标是降低上下文加载、route 判断、同步维护与执行流程
成本，而不是用 Skill 教模型如何思考。

非目标：弱模型教程、固定角色/cohort、普通计划/切片/Review 方法、每任务持久化、公开 route
菜单、无 evidence/admission 的自动知识沉淀、PR 创建或任何 force push。

## 公开能力（6）

| ID | 用户能力 | 公开入口 | 默认加载 |
| --- | --- | --- | --- |
| `F01` | 直接完成普通工程任务 | `wuyong-task-wizard` | Wizard 最小入口 |
| `F02` | 恢复当前工程已持久化任务 | `wuyong-task-resume` | 仅显式恢复 |
| `F03` | 建立/查询可复算代码地图 | `wuyong-code-map` | 仅领域意图 |
| `F04` | 从空项目建设、增量维护、晋升并投影可追溯 Business Map | `wuyong-business-map` | 显式调用或明确领域意图 |
| `F05` | 从 Business Map 研究外部领域知识，生成业务正确性 Review Pack 与离线 Knowledge Site | `wuyong-business-knowledge` | 仅显式或明确研究意图 |
| `F06` | 运行可恢复的 Managed Workflow | `wuyong-workflow-runtime` | admission 后 |

Wizard 是唯一任务生命周期入口。Code Map、Business Map、Business Knowledge、Workflow Runtime 仅因 Codex 领域
触发可靠性保持 discoverable，不构成用户菜单。旧 habit/loop/check-version 名称只无状态
归一化到当前 Wizard 能力，不安装或加载旧 Skill。

## 内部支撑能力

| ID | 能力 | 用户价值 | 关键边界 |
| --- | --- | --- | --- |
| `I01` | Scope drift detector | 轻量 workspace observation、no-touch、repository boundary 与 final actual diff | Dirty/expected paths 不是写入 ACL；clean tracked 不全量 hash；volatile ignored 不深扫；只阻断真实越界、no-touch 与 unrelated change |
| `I02` | Policy Enforcer | 普通本地可逆动作默认 allow，真实外部/安全风险三态判定 | force push/PR/secret 永久 block；未请求生产/费用/不可逆/仓库外动作阻断；不重复确认当前已明确请求 |
| `I03` | Verification Gate | 可证明的 real command/oracle/final diff/risk-related completion | 唯一完成权限；exit-code oracle 合法，不依赖 opaque Host route/review receipt |
| `I04` | Task Context | snapshot、CAS、lease、resume、跨平台安全存储 | 仅 admitted Managed |
| `I05` | Artifact Provenance | artifact integrity、trace、claim/source 与 proposal | Direct 默认不加载 |
| `I06` | Chrome Access | 普通浏览器交互、下载定位与 credential-sensitive adapter | 当前页面任务授权普通输入；raw cookie/token/profile 仍禁止导出 |
| `I07` | Diagram Capability / Facade / Adapter | 公共 Wizard 自动识别绘图意图，经 registry 解析 facade，调用独立 Archify Engine，并归一化 engine evidence | 用户无需选择内部 Module；普通任务零 probe；不拥有 Archify IR/schema/layout/renderer；engine PASS 不等于 task PASS |
| `I08` | Task Init | 显式项目 initialize/refresh/validate | 当前初始化任务授权全部选定项目内产物；不授予未来无关写权限 |
| `I09` | Skill Maintenance | Registry/capability/version 与外置 Git relation | 不自动升级/发布 |
| `I10` | Internal runtime packages | foundation、execution adapter、scope/test/verification helpers，以及 Managed Workflow 按需 Decision 因果追踪 | 不可路由、不对用户可见；旧 Decision Session 已删除，新图只记录关系且可重建 |

其中 I01 和 I10 是非注册 package；I02–I09 对应 8 个注册内部 Module。

## 关键用户场景

### 普通任务

用户给出目标后，Wizard 记录当前 workspace baseline，模型直接修改真正必要的项目内文件并运行
风险相关验证，最后依据实际 Git diff 收口。没有 path/Dirty/expansion 二次授权、route 选择、
完整计划、task id、context/artifact 或 reviewer cohort。development write task 在 code freeze 后自动执行
touched-scope Code Map sync 和 material Business Map admission；无 material knowledge 是正常 no-op，显式
full BUILD 与外部 Business Knowledge research 仍保持按需。目标开销：startup references 0、runtime modules 0、runtime artifacts 0、一次 final
workspace observation；普通本地任务用户交互仍为 0。

每次 Wizard 激活都必须采用 `opportunistic-safe-fanout` 并启用 multi-agent，不要求用户说出“中型任务”“跨模块”
或“多 Agent”。Scope Kernel 后由强模型主动物化至少一个安全 helper；普通任务可从 implementation path、上下游依赖、tests、frontend/
backend/native、Map 子图与 impact 中选择，trivial 或纯串行实现则使用最小只读复核 helper。blocking readonly helper 同样立即启动，Main 仅在真实消费点等待；新 surface
与 verification 可再次 fan-out。宿主不可委派时自动回退单 Agent，能力未知时可尝试一次轻量 spawn。不同写路径及无资源冲突
验证可并行；只有 capacity 内已请求且 Host 已观察到的 blocking helper 才成为等待目标；共享写冲突或精确命名的 resource-conflict writer 只串行相关 writer，readonly helper 与其他 writer 继续。主 Agent 复用一次 repo inventory/Graph 子图，当前任务内存 telemetry 记录 worker 重复
inventory、full search、Graph query 与 Git status/diff；Map 缺失不构成并行门禁。

当 Host available 时，用户可预期 Wizard 每次激活至少请求一个 temporary subagent；额外数量继续按
安全重叠、依赖、冲突、Host 容量与 live task-tree agents 动态决定。整个 task tree 同时最多 5 个 agents，
Main 计入，Direct/Managed/verification/nested helpers 合计最多 4 个；Host unavailable 才显式回退。
当前任务内存可区分 opportunity decision、spawn requested、spawn observed 与 native verified activation，并给出确定的
fallback reason；caller interval 不会升级为 native verified。重复 discovery 可归因到 assignment 与真实
worker identity。实际 overlap 只报告并发效率，真实 wall-clock speedup 仍要求同类 single/parallel A/B。

Wizard 对 PASS、partial、blocked、unverified 和 readonly 任务统一在所有最终动作完成后读取 Host-local
system clock，并把带 UTC offset 的 `系统时间：YYYY-MM-DD HH:MM:SS ±HH:MM` 作为用户可见报告最后一行；
时间读取失败显示 `unavailable`，不会伪造时区或改变主任务正确性状态。

### 方案讨论

用户可预期 Wizard 不会把其判断当作默认事实，也不会为了迎合而隐藏反例或更优方案。Wizard 会用证据、约束和权衡验证前提；判断正确时可以明确支持，错误或证据不足时会分别说明反证或不确定性，同时保持用户目标与授权边界不变。

### Diagram artifact

用户明确要求 architecture、workflow、sequence、dataflow、lifecycle 等 diagram 时，公共 Wizard
自动经确定性 route 与 internal registry 加载 Diagram Capability；用户无需知道内部 Module 名称。
普通任务或明确否定绘图的请求不会启动 facade 或探测 Archify。mouse-skill 通过稳定公开 CLI 使用
独立安装的 Archify Engine，并负责
任务上下文、类型路由、输入/输出适配、engine 可用性与能力探测、调用结果归一化，以及与 Policy、
Artifact 和 Verification 的衔接；Archify 负责 Typed IR、schema、diagram-specific validation、
layout/routing、rendering、viewer、visual-check、export 与 architecture delta。
Archify 2.16 的 `deliver` 将 HTML 与同 stem JSON receipt 作为事务交付对，公开 headless `export`
生成独立 SVG/PNG；adapter 验证 source/output/receipt identity 后，才把这些产物交给后续验证。
自动 visual-check 对每个视觉 case 计算十项 objective，但其通过只表示自动 engine evidence；
`visual_review_status=pending`、human review 未执行与 `task_verification=not_evaluated` 保持权威分离，
不能由自动截图、receipt 或模型检查越权升级。

engine 不可用、版本/能力不足或类型不支持时，结果必须明确失败或按请求允许的 deterministic legacy
compatibility fallback 处理；CLI 已开始执行后的 non-zero exit、无效 receipt 或 validation/delivery/
export/visual-check failure 不得降级到旧 renderer 来伪造成功。Archify 的 artifact/receipt PASS 只构成 engine
evidence：Direct 模式在本次任务内临时交给 Gate，Managed 模式才通过既有 Artifact Provenance 与
Workflow links 持久化。无论哪种模式，只有 Verification Gate 能结合任务范围、事实正确性和验收条件
判定最终状态。

### 高风险写入

Scope 记录任务前 Dirty/base states 以区分既有修改与本任务变化，但 Dirty 状态本身无阻断权；
expected paths/roots 是初始 hint，必要 supporting/test/generated files 可直接修改；只有 exact
expected path 自动映射 requested change，root 后代仍需确定性 test/generated 分类或执行后的
supporting rationale。final audit 以 actual diff 分类并保留 `no_touch`、repository boundary、
rename/ignored/volatile 诊断。完整性有效的旧 Scope Session 会自动归一到 v5；缺失 branch 时只有
HEAD 未漂移且 live branch 精确匹配才绑定，不要求用户重复确认，也不会把不确定 drift 写成成功。
无尾斜杠 `no_touch` 仍递归保护目录；Git stat-only 噪声不会冒充 actual diff；Managed Workflow
的 ignored context/artifact 由独立完整性合同管理，不污染普通源码 Scope。
同一 audit phase 的 Git fact 只采集一次；current Session 不进入 legacy migration，verification
generated diff 的 reclassification 复用同一 canonical observation。volatile ignored tree 只做 Git
路径裁剪，显式 hard-boundary ignored content 仍计算内容 fingerprint，不能从优化中逃逸。
旧 Session 若没有显式 hard-boundary 内容指纹，不会用 mtime 猜测为安全；真实用户 `no_touch`
继续阻断，只有可证明并非用户硬约束的旧 hint 才能通过正常 Scope contract update 移除。
Policy 允许普通项目内 shell/test/build/browser/knowledge/context 动作；destructive target
parser、secret、未请求 production/payment/irreversible external/repository-external/publish 与用户
readonly/freeze 仍是确定性边界。Verification 使用真实命令与最终稳定 diff；标准 exit-code
oracle、足够的截断摘要和可解释的验证生成变化可以 PASS，不再依赖一次性 opaque Host admission。
本地 process lifecycle 由 Execution Adapter 的 trusted task-owned process registry 管理，不进入
Policy serialized request；无 live registry identity 的进程不能因 caller boolean 或记录文件而被停止。
旧 command guard、普通 reviewer 与独立 review 报告 facade 已移除；Policy 是唯一动作授权判定，
Verification Gate 是唯一完成判定，底层 helper 不形成重复控制层。

### Managed Workflow 与恢复

显式或确需跨会话/有界恢复/长期正式 ownership 或持续写入协调的任务，admission 后才创建 project-local
snapshot 与 artifact。Runtime 保留 CAS、lease/path conflict、failure fingerprint、unknown
outcome reconciliation、worker identity、artifact links 和 adaptive recovery signals。兼容字段
10/3/2 只触发 change-hypothesis/replan/gather-evidence，不再终止仍有合理新路径的本地任务。
Task Context 更新时把旧 current snapshot 作为 historical revision/digest CAS base，同时要求新候选
绑定 Workflow 已推进后的 current canonical state；历史 state hash 不冒充当前事实，错误的当前 state
或 CAS 条件都在原子替换前失败并保留旧快照。
内部执行只由 `workflow_orchestrator.py` 与 `autonomous_loop.py` 的 canonical admission/state
合同推进；state 更新使用兼容旧版本且有界等待的安全锁，仓库路径和 result intake fail closed，
`partial` 只能由同一 worker identity 推进到最终结果，terminal result 不可重开或覆盖。旧
dispatcher 第二 CLI 已删除，HMAC、预算、deadline、state seal 与验证保障不变。
当 admitted Managed Workflow 明确需要 persistent decision trace 时，用户还可以得到“依据什么、哪个
Decision 导致哪个 WorkUnit、哪个 Artifact 由什么验证、失效后影响哪里、同类历史结果如何”的确定性
查询。该能力不增加公开入口或普通 Direct Execution 成本；先例是结构化候选，不使用向量数据库，
影响分析只报告复核范围，不篡改 Workflow、Business Map、Artifact、Policy 或 Verification 的状态。
只有实质工程 Decision 才创建记录；明确 precedent/impact/trace 查询只读既有 Managed 记录。各权威
系统先完成自身提交，Wizard/host 再执行增量图同步，worker result 或普通 artifact link 不会被冒充为
Artifact Provenance 或 Verification Gate 结果。
Resume 只读校验 canonical snapshot 并回到 Wizard，不建立第二套状态机；多个 snapshot 优先按
explicit id、lease/workflow/run、workspace/branch 匹配与 latest valid incomplete 自动选择，workspace
drift 优先自动 reconciliation。latest 不能覆盖业务目标差异：同仓同 branch 的多个不同目标没有
dominance 时返回 ambiguity，只有同等可信且业务结果不同才询问。completed history 先走轻量
metadata inventory；存在 unfinished shortlist 时不再为每个 completed 历史任务完整读取 workflow
state。若全部候选均已完成，仍按安全选择需要验证候选 state。

### 验证分层与性能回归

Quick 是几十秒级 Tier-1 smoke；Targeted 运行对应 Runtime 的完整 selftest；Full 保留发布级全部
leaf 覆盖。suite DAG 去除 wrapper/aggregator 重复；同一 suite 进程内，同一非 CPU class 的
Git/index/process/global filesystem 检查使用进程全局锁串行，外部 suite 不受该锁协调。性能回归主要断言 Git subprocess、files hashed、repository walk 和 state-load
次数，不因机器 wall-clock 波动放宽安全语义或测试覆盖。

### 代码与业务地图

Code Map 的显式 BUILD/UPDATE 与 Wizard development accumulation 共存；自动路径只读取 final diff 的 touched scope，
缺失 Map 创建 partial seed，不做 full scan，也不索取二次确认；仍保留 repository boundary 与 `no_touch`。
它保留源码/route/component/dependency/test candidate 和影响图谱；前端 page/component
要求非空 evidence refs 与闭包引用。Business Map 保留页面、控件、业务语义、导航路径、结构化
manual testcase mapping、source quality、claim/source、adoption、review-required 与 no-vendor；
外部资料 intake 归 Business Map 并复用 canonical source/claim linter。空 claims、类型绕过、
review-required adoption 与 vendor token 变体均 fail closed；静态候选和未经证实的 claim 明确
标为未验证。Wizard 可为 material task evidence 创建 lightweight incremental bootstrap 并走唯一 PROMOTE；
用户明确初始化/更新 Business Map 时自动选择配置/manifest/项目默认 root，并创建
缺失的最小 source registry、ontology 与 graph manifest；分析请求仍可 proposal。两者只由显式
调用、领域复合触发词或 code-freeze 后的 development accumulation 条件路径 lazy-load；普通任务启动不加载。

Business Map 同时提供 Explicit Knowledge Construction 与 Incidental Knowledge Promotion：前者从空目录
bootstrap，经 Evidence→Candidate→Prospective Admission→Deterministic Validation→Transactional Publish
建立 canonical map；后者把任务观察、用户事实、Code Map/runtime evidence 或 Business Knowledge proposal
保存为 Candidate，再安全晋升或保留 Gap/Conflict。轻量 transaction 可在 Candidate、staging、canonical
publish、page publication 或 Decision 附近 crash 后 retry/recover，不引入 Workflow Runtime。MAINTAIN、
PROMOTE source update 与 supersession 共用 invalidation，只让同 Pack 真正重新验证的依赖恢复 current。
PROJECT 只从 committed snapshot 按 Knowledge Page→Coverage→CONTEXT→check 生成 projection。
CONTEXT 包含 preferred term、reviewed bounded short definition、aliases、Core Entities/Relationships、
Important Ambiguities 和 canonical pointers；claim/value conflict 可以绑定一个 canonical entity，并显示
predicate 与冲突 values。它保存 source/canonical hash、检测 stale/人工漂移，空 Map 不生成，详细
source/claim/graph 仍按需查询 Business Map。

Entity 使用 `namespace+type+canonical_key` 稳定复用，同 key 的 hardware/software identity 不合并。
Ontology predicate semantics 区分 single 与 multi，并结合 valid_from/valid_to 判断冲突；多值事实默认安全
共存，single 同期异值进入 Conflict 而不选 winner。Machine-readable Candidate action contract 决定各 record
type 的 transition，defer/reject/update-missing/conflict 不得降级为普通 fact；duplicate decision 反映 canonical
review/conflict/stale 状态。Candidate Pack 绑定稳定 target KB identity，目录移动不改变身份，KB-A Pack 不能
写入 KB-B。

Business Map Coverage 按每个 Entity/Business Scope Object 报告 identity、definition、purpose、relationships、
business_rules、workflow、inputs_outputs、constraints、verification、source_coverage 的具体状态，并给出
aggregate 与 config `business_scope` gap；它不与 Business Knowledge Coverage 合并。BUILD/PROMOTE 分开报告
execution status 与 knowledge status；结构与 transaction 成功但 reviewed knowledge/coverage 不完整时仍明确为
partial，而不是宣称完整知识库建设成功。

Business Knowledge 不复制 Business Map 或 Code Map。它把 Project Business Truth（Business Map）
作为强制只读前置，联网补充 External Domain Knowledge，并以 Source→Claim→Knowledge provenance、
10 维 Coverage Matrix、冲突/时态/新鲜度和 L0–L4 合同判断知识能否用于业务正确性 Review。L3 只有
business rules、failure modes、edge cases、testing/acceptance 等关键维度均有 review-usable evidence，
且没有 critical gap/conflict 时才成立；普通 10 维完整 Topic 仍为 L3，只有版本历史、互操作性、标准
比较或高级失败分析等 Topic-specific Expert Depth 有 Claim 支撑时才升 L4。Business Map node 不再机械
一对一建页：review-relevant entity 可成为 standalone Topic，概念/对象/子步骤成为 supporting entity，
source/alias/generated 辅助节点 excluded；显式 conceptual identity/关系支持 N:1 consolidation，Domain
taxonomy 优先复用 Business Map hierarchy，否则只生成标为 derived_navigation 的导航元数据。

输出默认位于调用时 cwd 的 `business-knowledge/`：JSON/JSONL 与统一 Graph IR 是事实源，Claim-bound
Topic Synthesis 派生 Overview、核心概念、Domain Model、Normal Flow、设计理由、示例和常见误解；静态
HTML 以技术知识文章作为可离线浏览、搜索并切换 Reading/Review Mode 的主要人类界面，真实关系与流程
才投影 inline SVG。`review/review-pack.json` 为后续 Agent Review 提供带 normative/authoritative/
advisory authority 分类的规则、不变量、失败模式、边界与验收。`update` 根据新/变实体、关系、stale/
current-sensitive source、gap、conflict 与 single-source critical claim 返回下一轮真实研究 packet。研究结论只
生成 Business Map adoption proposal，不直接修改 Business Map；没有有效 Business Map 或真实 Web
能力时 fail closed，不使用模型记忆伪造 Evidence。

两个 Map 共享内部 `wuyong-graph-ir/v1` 关系投影，Business Knowledge 直接复用该合同且不修改 Graph core。Code Map 可将 legacy 图谱和
Python AST/regex candidate 适配为稳定实体；Business Map 保留 Source/Claim/ontology 事实链，同时投影
identity、alias、same_as、conflict、temporal/supersession，并以 evidence-backed bridge 连接业务行为、
Feature、Business Object、UI/Device 与 Code/API/DB/Test 节点。Graph IR 是离线 JSON/JSONL + SQLite
索引和 deterministic query 的可重建交换层，不替代领域事实源，也不包含 GraphRAG、embedding 或外部
Graph DB。普通 Direct 小任务不加载 Code Map、Business Map、Business Knowledge 或 Graph IR。
显式 Business `canonical_key` 是跨 revision entity identity 来源；legacy ID 改名只改变兼容投影，
不改变 stable node/alias/relation identity。相同 namespace/type/canonical key 的多条 legacy 主张
确定性冲突而非 last-write-wins。Evidence source 与具体 observation 分离，增量 revision 可同批加入
evidence 与引用它的事实，但不会取得 Source/Claim 或 Verification authority。

### Artifact、Knowledge 与 Correction

raw logs、trace、截图、录屏、JSON 和二进制进入 Artifact；Context 只保存摘要、manifest、
handoff 和 links。anchored read 将路径、对象/祖先 identity、size 与 SHA-256 绑定，claim 的
`evidence_refs` 和 knowledge 的 `source_links` 必须闭包到同一 manifest digest；真实 bytes secret
scan 不能被调用方自报绕过。仓库当前没有 restricted adapter，因此 restricted evidence 固定
fail closed。稳定知识先以带 material rationale 的 proposal 表达，区分
`verified|assumption|not_knowledge` 并保留来源与 residual risk。Correction 只在显式纠错、
重复错误、稳定项目 gotcha 或用户要求时 proposal；不对每个失败反思或自动写长期规则。

### 外部与宿主能力

Chrome Access 允许根据任务复用或启动正常/隔离 Chrome，普通 click/type/hotkey/right-click 与
任务明确要求的网页状态变化不再重复确认；下载与执行分离，zip/jar/js 等扩展名不因下载本身
阻断。credential 原文不进入仓库或 evidence，OpenTest/AutoTest 仍禁止由浏览器启动。内部
execution adapter 对命令做参数级限制、timeout、截断、task-owned process identity、
artifact 捕获、unknown outcome 与 redaction。宿主无 delegation 时自动单 Agent，不阻断。
Archify 是 MIT License 的独立外部 Diagram Engine；mouse-skill 只发现已配置安装并调用公开 CLI，
不自动安装、不复制源码、不 import engine internals，也不把开发环境仓库路径写入正式合同。

## 业务对象

| 对象 | 所有者 | 说明 |
| --- | --- | --- |
| Scope Session | Scope drift detector | branch/HEAD、baseline file states、preexisting dirty、actual task diff、no-touch |
| Policy Decision | Policy Enforcer | action taxonomy 与确定性三态结果 |
| Verification Evidence | Verification Gate | command/oracle/output/acceptance/scope/review provenance |
| Current Snapshot | Task Context | project-local 单快照；historical revision/digest CAS base 与 current canonical workflow state 分离绑定 |
| Workflow State | Workflow Runtime | work units、recovery、reconciliation、ownership |
| Artifact Manifest | Artifact Provenance | 安全路径、anchored identity、hash、size、secret scan 与 evidence/source digest links |
| Diagram Request / Result | Diagram Capability | mouse-skill task context 与 opaque Archify source/receipt 之间的稳定适配；不复制 Archify IR 或 receipt schema |
| Diagram Engine Evidence | Archify + Diagram Capability adapter | engine validation/transactional delivery/public export/十项 visual-check 结果与 artifact identity；不拥有人类视觉审查或 task completion 状态 |
| Code Graph | Code Map | 节点、边、证据、置信度、影响/行为查询 |
| Project Business Truth | Business Map | 项目声称的 Product/Feature/Behavior/Scenario/source/claim/ontology |
| External Domain Knowledge | Business Knowledge | 来源分级、claim、规则、不变量、失败/边界、验收、冲突、时态与 freshness |
| Review Knowledge Pack | Business Knowledge | 按 Business Map entity 查询的业务正确性审查输入；由结构化事实层生成 |
| Unified Graph Projection | 两个 domain adapter + 内部 Graph IR | 稳定 identity、时态关系、evidence exchange 与跨域查询；无事实/完成权限 |
| Legacy Normalization | Wizard | telemetry-free alias 到 preference/modifier 的无状态转换 |

## 成功与失败边界

成功需要风险相关的真实命令/oracle、最终 actual diff 与 scope compliance 支持；形式化 mapping
只在能增加行为变更证据时要求。
状态只能是 `pass|partial|blocked|unverified|waived_by_user`；waiver、worker 报告、缓存、计划或
无 oracle 的任意命令不能冒充 pass；项目标准 test/lint/typecheck/build 的 exit code 合同本身是合法 oracle。

安全能力不可因模型增强删除：workspace baseline、no-touch、repository boundary、credential/production/
irreversible/publish 边界、CAS、lease、failure fingerprint、unknown outcome、artifact
integrity 和 source/claim provenance 均必须由确定性实现或外部 adapter 支撑。

## 当前验证缺口

- 当前 Windows 主机可运行 Windows snapshot 与静态 fixture；POSIX 专项行为需由 Linux/macOS
  环境实际执行，不能把 Windows 上的 skip 写成 pass。
- 浏览器、生产系统和 credential-sensitive 外部动作仍依赖真实宿主授权与可用 adapter。
- Archify 需要独立安装且满足受支持的公开 CLI version/capability；缺失或不兼容时 Diagram Capability
  fail closed，只有请求明确允许且类型/能力完整覆盖时才可进入 legacy compatibility fallback。
- restricted evidence 当前没有平台 adapter，Artifact Provenance 会 fail closed，而不是把 SKIP 或调用方自报 redaction 写成 PASS。
- 静态代码/业务图谱证明结构和 provenance，不自动证明运行时业务行为。

## 更新触发器

公开入口、discoverable 数量、用户场景、内部能力边界、成功/失败状态、持久化与恢复语义、
Code/Business Map/Business Knowledge 归属、外部适配或重要验证缺口变化时，同一提交更新本文件和 CHANGELOG。
