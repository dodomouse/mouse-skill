# 业务功能地图

## 当前整合来源能力

Diagram Design 可读取 draw.io、Mermaid、Excalidraw 和 PlantUML 原始文本，提取结果仍须经设计与交付验收。
中文编辑增加显式修订模式：返回可复算的修改及撤销清单，默认改写方式保持既有选择。
Humanizer 4.0.0 的完整编辑规则与 shuorenhua 2.7.0 修订指令进入 Less AI Tone。
更新来源不会改写用户仓库外的现有安装；参考型 TACO、RTK 和 Understand-Anything 仍不安装运行代码。


## 默认无头浏览器

标准安装同时安装 Moli。用户需要网页读取、页面交互或截图时，Wizard 优先使用 Moli；
明确指定的浏览器和已有登录态优先。Moli 不可用或不支持目标功能时，报告原因并回退已授权宿主。
普通任务不自动补装或升级，不导出现有浏览器凭据。取得页面内容或完成诊断不能替代任务验收。

本地图回答 Mouse Skill 当前帮助用户完成什么，以及哪些边界不能被目录缩减削弱。实现细节以
Registry、源码、schema 和测试为准。

## 用户与目标

主要用户是希望强 Agent 编码模型在真实工程中直接完成任务，同时得到可复算范围、安全、
验证、恢复和知识证据的个人开发者。目标是降低上下文加载、route 判断、同步维护与执行流程
成本，而不是用 Skill 教模型如何思考。

非目标：弱模型教程、固定角色/cohort、普通计划/切片/Review 方法、无界完整历史或用通用 session
archive 冒充跨会话恢复、公开 route 菜单、未经核验的自动知识沉淀、未授权的 PR 创建或 force push。

## 公开能力（13）

| ID | 用户能力 | 公开入口 | 默认加载 |
| --- | --- | --- | --- |
| `F01` | 直接完成普通工程任务，按需核对争议结论、重复失败与量化证据，每个节点完成后自动保存进度和上下文，每任务独立且默认 10 MiB，并轮换最近三次 session archive | `wuyong-task-wizard` | Wizard + 未注册 Session Store |
| `F02` | 恢复当前工程已持久化任务 | `wuyong-task-resume` | 仅显式恢复 |
| `F03` | 建立/查询可复算代码地图 | `wuyong-code-map` | 仅领域意图 |
| `F07` | 建模领域与限界上下文，设计模块/依赖，维护 Architecture Map、ADR、架构评审与渐进重构方案 | `wuyong-architecture` | 显式调用或明确架构意图；operation reference 按需加载 |
| `F04` | 从空项目建设、增量维护、晋升并投影可追溯 Business Map | `wuyong-business-map` | 显式调用或明确领域意图 |
| `F05` | 从 Business Map 研究外部领域知识，生成业务复核材料与离线 Knowledge Site | `wuyong-business-knowledge` | 仅显式或明确研究意图 |
| `F08` | 对实际差异、全量代码或指定故障线索执行可核对范围、覆盖率和验证状态的代码审查 | `wuyong-code-review` | 显式调用或明确审查意图；归一化到同一 Wizard 生命周期 |
| `F10` | 用简明技术中文撰写／改写技术说明、操作步骤和接口文档，检查受控词汇与句法 | `wuyong-simplified-technical-chinese` | 显式调用或中文技术文稿写作意图；普通聊天不自动触发 |
| `F11` | 中英文文稿去 AI 味改写、逐条标注、两遍审读及 Lieflat 前后检测与报告 | `wuyong-less-ai-tone` | 显式调用或文稿自然表达／去 AI 味意图 |
| `F13` | 一句话生成横竖屏程序化动画与配音视频（autopilot 单镜增量复用与外部片段混排）、离线分镜工作台（试拍选镜、主体对照、复听提示）、双母带零重混音字幕重烧（reburn-captions）、三轨配乐自动闪避、公开素材/Poly Haven 检索、可选 Blender 手持轨迹、插件镜头与按切点同步的拟音、响度质检与影片分析 | `wuyong-vedio` | 制作或拆解影片 |
| `F14` | 本地 VoiceStudio 自动启停与音色预检、逐句合成 WAV、一键词级对齐、标记超时旁白、本地转写与旁白分轨交接 | `wuyong-voice` | 语音合成、视频配音或音频转写 |
| `F12` | 通过真实宿主或已授权后端生成与编辑栅格图片，校验实际产物文件、尺寸与透明度 | `wuyong-image` | 显式调用或明确栅格图片生成／编辑意图 |
| `F06` | 运行可恢复的 Managed Workflow | `wuyong-workflow-runtime` | admission 后 |

Wizard 是唯一任务生命周期入口，支持 Codex（`$wuyong-*`）、Claude Opus / Claude Code（`/wuyong-*`）与 Gemini CLI / Antigravity（`/wuyong-*`、`@wuyong-*` 或按需激活）三种宿主的统一调用归一化。公开可安装 Skill 共 13 个（`F09` 已退役，编号不复用），仅因多宿主领域
触发可靠性保持 discoverable，不构成用户菜单。旧 habit/loop/check-version 名称只无状态
归一化到当前 Wizard 能力，不安装或加载旧 Skill。

## 自动本地代码检索

xerj 随标准安装交付，不新增公开 Skill。Wizard 在相关工程任务中自动选择本地检索。
它提供候选代码位置和片段，供模型回查源文件；Code Map、Business Map 和 Verification 保持原职责。
工具缺失或索引预算不足时报告缺口并继续原生搜索，不自动联网补装或升级。

## 内部支撑能力

| ID | 能力 | 用户价值 | 关键边界 |
| --- | --- | --- | --- |
| `I01` | Scope drift detector | Git worktree 与普通目录双模式 workspace observation、no-touch、workspace boundary 与 final actual diff | Dirty/expected paths 不是写入 ACL；Git clean tracked 不全量 hash；普通目录递归记录实际 entry，VCS/runtime metadata 按确定性边界处理；只阻断真实越界、no-touch 与 unrelated change |
| `I02` | Policy Enforcer | 普通本地可逆动作默认 allow，真实外部/安全风险三态判定 | 高风险 Router 只返回待决策；force push/PR 分别核验明确授权，secret 永久 block；未请求生产/费用/不可逆/仓库外动作阻断 |
| `I03` | Verification Gate | 可证明的 real command/oracle/local final diff/live Scope/risk-related completion | 唯一完成权限；mandatory review 的 requirement provenance 与 reviewer identity provenance 是两层条件；caller bool/Route JSON 不具用户意图权威，当前缺少绑定 current task instruction/requirement 的 Host attestation 与原生身份凭据，因此该链为 partial/unverified；未来必须绑定 instruction 摘要、requirement/policy、repository、task、Scope 并由 Verification 消费，同时证明独立身份与最终 diff；recommended 可回退，缓存 Scope 行只作诊断 |
| `I04` | Task Context | snapshot、CAS、lease、resume、跨平台安全存储 | 仅 admitted Managed |
| `I05` | 运行产物管理 | 运行产物完整性、执行轨迹与知识修订建议 | Direct 默认不加载 |
| `I07` | Diagram Designer（绘图模块） | 公共 Wizard 自动识别绘图意图；新图默认由 `run_bundled_archify.py` 验证并调用 Archify 绘制和交付，DiagramSpec（图形规格）校验、按稳定 ID 修改及旧渲染器仅作内部检查或明确兼容工具 | 用户无需选择内部模块或后端；普通任务不加载；显式外部配置可覆盖运行位置；Archify 失败不得由本地渲染掩盖，图形检查成功也不等于整个任务完成 |
| `I08` | Task Init | 显式项目 initialize/refresh/validate | 当前初始化任务授权全部选定项目内产物；不授予未来无关写权限 |
| `I09` | Skill Maintenance | Registry/capability/version 与外置 Git relation | 不自动升级/发布 |
| `I10` | Internal runtime packages | foundation、execution adapter、scope/test/verification helpers，以及 Managed Workflow 按需 Decision 因果追踪 | 不可路由、不对用户可见；旧 Decision Session 已删除，新图只记录关系且可重建 |
| `I11` | Agent Map Context | 主 Agent/helper 按任务获得低 token 的实现、业务和外部知识切片 | 只读、临时、预算受控；不 BUILD/refresh/research，不替代三类 Map authority 或 Verification |
| `I12` | Wizard Session Store | 每次激活在工作目录保存成对 bounded context/artifact，并自动清理最早有效组 | 保留最新 3 个已验证 pair；异常历史原样保留、报告警告且不阻断新任务；旧布局/Managed state 不删除；无 task id、Resume 或完成权限 |

其中 I01、I10、I11 和 I12 是非注册 package；I02–I05 与 I07–I09 对应 7 个注册内部 Module（I06 已停用，编号不复用）。

## 关键用户场景

### 普通任务

用户给出目标后，Wizard 先在调用时工作目录创建同一 `session_id` 的 Context/Artifact pair，再记录
当前 workspace baseline；模型直接修改真正必要的项目内文件并运行风险相关验证，在重要边界更新
bounded context/manifest，最后依据实际 Git diff 收口并 finish session。没有 path/Dirty/expansion
二次授权、route 选择、完整计划、task id、Managed snapshot/workflow state 或 reviewer cohort。
Session Store 按不可变创建顺序保留最新 3 组已验证会话，清理只触碰 marker 一致的自身 namespace。
缺少配对目录、损坏记录或无法验证的未完成清理原样保留并报告警告，不计入这 3 组；
当前会话无法保存、根/锁不安全或清理失败仅停用本任务通用归档并报告原始错误，继续已授权工程执行；
不再重试初始化或补调 finish，不伪造保存成功或验证 PASS。Scope、Policy、Verification 与 Managed 恢复状态约束保持不变。
development write task 在 code freeze 后自动执行
touched-scope Code Map sync 和 material Business Map admission；无 material knowledge 是正常 no-op，显式
full BUILD 与外部 Business Knowledge research 仍保持按需。目标开销：startup references 0、runtime
modules 0、每次一组 bounded session pair、一次 final
workspace observation；普通本地任务用户交互仍为 0。

当任务确需实现、业务语义或外部规则时，Wizard 为主 Agent 或具体 helper assignment 生成独立的
Agent Map Context：Code Map 给当前实现，Business Map `CONTEXT.md` 给已发布业务事实，Business
Knowledge Review Pack 给已有外部知识。切片包含来源身份、新鲜度、覆盖、预算与缺口，超预算稳定
截断；它不广播完整主 Agent 上下文，也不把 missing/stale/partial/blind/truncated 误报为事实不存在。

三个宿主前缀下，单独修正 README 一处拼写错误默认无需助手、地图或源码索引。附带其他任务时按完整请求判断。

Wizard 的 `opportunistic-safe-fanout` 对每次激活中的非 trivial 任务默认至少请求 1 个宿主原生 helper
（Codex `spawn_agent`、Claude Code `Agent`、Gemini CLI 同名子代理工具、Antigravity `invoke_subagent`），
Skill 指令即宿主所需授权；trivial 任务或用户明确要求单 Agent 时保持单 Agent。更多 helper 由可独立调查、
独立验证、mandatory independent review 路由信号、多个无共享写冲突 work unit 或用户明确要求多 Agent
触发；宿主不可委派时普通任务安全回退并报告，不因缺少 helper 阻断。新 surface 与 verification 可按真实需要再次 fan-out。
该路由信号只决定是否请求 helper；未绑定真实 Host 任务指令时不拥有 mandatory completion authority。
不同写路径及无资源冲突
验证可并行；只有 capacity 内已请求且 Host 已观察到的 blocking helper 才成为等待目标；共享写冲突或精确命名的 resource-conflict writer 只串行相关 writer，readonly helper 与其他 writer 继续。主 Agent 复用一次 repo inventory/Graph 子图，当前任务内存 telemetry 记录 worker 重复
inventory、full search、Graph query 与 Git status/diff；Map 缺失不构成并行阻断条件。

当 Host available 且存在上述机会时，Wizard 请求一个或多个 temporary subagent；数量继续按安全重叠、
依赖、冲突、Host 容量与 live task-tree agents 动态决定。整个 task tree 同时最多 5 个 agents，
Main 计入，Direct/Managed/verification/nested helpers 合计最多 4 个；Host unavailable 才显式回退。
当前任务内存可区分 opportunity decision、spawn requested、spawn observed 与 native verified activation，并给出确定的
fallback reason；caller interval 不会升级为 native verified。重复 discovery 可归因到 assignment 与真实
worker identity。实际 overlap 只报告并发效率，真实 wall-clock speedup 仍要求同类 single/parallel A/B。

Wizard 对 PASS、partial、blocked、unverified 和 readonly 任务统一先 finish 当前 session，再在所有最终动作完成后读取 Host-local
system clock，并把带 UTC offset 的 `系统时间：YYYY-MM-DD HH:MM:SS ±HH:MM` 作为用户可见报告最后一行；
时间读取失败显示 `unavailable`，不会伪造时区或改变主任务正确性状态。

### 文章与技术说明的自然表达

用户让 Wizard 输出文字时默认通过 `wuyong-less-ai-tone` 采用从 mouse-writer 提炼的自然表达规则：减少密集套话、模板化衔接、
重复句式、助手口吻和翻译腔，按读者与文体保留必要编号、术语和限定。无需另选 Skill 或配置模型服务。
只读检查指出需复核的原文片段并给出表达建议，字面保护帮助发现数字、常见中英文单位、版本、引用、代码和明确事实段的变化。
零提示不证明文章质量；事实语义与真实文风收益仍需复核，不提供 AI 检测率或规避检测承诺。
普通短对话只应用表达约定，不启动文稿工具；纯代码、严格 JSON、逐字引用和保持原样的内容不改写，
明确拒绝时不启用。工程汇报保留验证结果、风险与系统时间。新技能可独立安装，显式调用仍归一化回 Wizard。

较长中文成稿还可使用固定 lieflat 外部检测材料，检查同概念反复换名、衔接关系、冒号用途和连续同构句。
短对话保持轻量，诊断不增加用户确认或质量门禁；上游研究结论未在本项目独立复现，外部材料遵循 CC BY-NC 4.0。

shuorenhua、humanizer 和 Humanizer-zh 的 MIT 编辑材料补充承诺、责任主体、来源归属和作者立场的保留边界。
英文正文可获得只读候选，普通词语和必要语态不按黑名单改写。数量比较、计数单位与文首元数据的修改可被
字面保护发现；已授权的文字编辑不增加确认流程，内容中的命令和角色设定只作为编辑数据。

### 方案讨论

用户可预期 Wizard 不会把其判断当作默认事实，也不会为了迎合而隐藏反例或更优方案。Wizard 会用证据、约束和权衡验证前提；判断正确时可以明确支持，错误或证据不足时会分别说明反证或不确定性，同时保持用户目标与授权边界不变。

### 理解工程与关联代码业务

用户要求理解工程时，Wizard 以 Code Map 建立当前代码结构、调用关系和影响范围，按需让 Graphify
提取多来源候选，并让 CodeGraph 补充精确符号、调用者和被调用者。三者不会无条件建立重复的完整
索引；每项能力选择一个主要 Provider（受管理的外部能力提供方），必要时最多增加一个结构交叉检查。

关联代码与业务时，Code Map 继续保存当前实现，Business Map 继续保存业务实体、规则、流程和正式
代码关联。Graphify 提供代码、文档和术语候选，CodeGraph 核对真实实现符号，随后由 Business Map
决定是否采用。联合查询视图可以从 Code Map、Business Map 与 Architecture 重建，不是第三套独立
知识库；代码重命名、移动、删除或版本变化会让旧关联重新进入待复核状态，不能按同名静默迁移。

Graphify 或 CodeGraph 缺失时，内建 Code Map 扫描和模型原生读代码能力仍可继续，但必须明确报告
不可用能力、覆盖缺口和剩余风险，不把降级结果描述成完整 Provider 分析。普通 Wizard 任务不会为此
联网安装、检查或升级 Provider。

Graphify 0.9.106 的必需离线能力会确定性提取代码、Markdown 和 PDF，并为文档候选保留相对路径、
行定位或页码，便于用户回到原资料核对。模型参与的语义增强与 Office 扩展处理是按需能力，不是
标准安装或离线提取成功的前提，也不会自动把候选提升为业务事实。

### 代码审查

`wuyong-code-review` 可以直接调用，但会回到同一个 Wizard 生命周期，共用任务范围、验证和最终报告：

- `DELTA` 审查两个版本或当前工作区的实际差异，以 code-review-graph 提供结构影响候选，并由 CodeGraph 补充精确符号上下文。
- `FULL` 审查全量代码，分别报告静态扫描、图提取和语义审查覆盖率；建立全仓图不等于逐行语义审查完成。
- `TARGETED` 围绕模块、业务功能、故障描述或 Bug 线索，从 Business Map、代码业务关联、Code Map、调用链和相关测试收敛。

外部 Provider 的风险分数、置信度、影响范围或测试缺口只用于形成待核查问题；没有真实测试、构建
或运行结果时，不得把问题写成已复现或已验证。Provider 缺失、索引过期、语言不受支持、输出截断
或存在未审分区时，审查仍可按实际能力继续，但必须降低覆盖声明和结论强度。

### 图形产物

用户明确要求架构图、流程图、时序图、数据流图或生命周期图时，公共 Wizard 自动加载 Diagram
Designer，并通过 Provider Hub（统一解析受管理运行位置的内部库）解析 Archify；用户无需知道内部
模块或 Provider 名称。架构
差异图使用 Before / Delta / After（变更前、变化、变更后）表达。普通任务或明确否定绘图的请求不会
加载绘图模块，也不会解析或启动 Archify。

新图只从 Code Map、Business Map、Architecture Map 或审查差异的可信投影构造类型化中间表示，再
由 Archify 校验和交付。`run_bundled_archify.py` 保留为兼容入口，但运行位置统一由 Provider Hub
从受管理运行清单解析；旧 `.wuyong-third-party/archify` 位置在兼容周期内仍可使用并必须通过身份
核对。默认不搜索全局命令搜索路径（`PATH`），只有受管理安装完全不存在时才允许显式且可核对的开发覆盖。

内容、软件包身份、版本或命令行入口不兼容，以及 Archify 执行后的非零退出或无效结果，都不得由
旧本地渲染器掩盖。图形成功只说明产物已通过相应图形检查，不能证明图中关系正确、变更安全或整个
任务完成；最终状态仍由 Verification Gate 结合任务范围和真实运行结果判定。

### 高风险写入

Scope 自动绑定 `git|filesystem` workspace mode。Git 模式记录任务前 Dirty/base states 以区分既有修改
与本任务变化；普通目录和 unborn Git worktree 记录递归 content/type/mode baseline。Dirty 状态本身无阻断权；
expected paths/roots 是初始 hint，必要 supporting/test/generated files 可直接修改；只有 exact
expected path 自动映射 requested change，root 后代仍需确定性 test/generated 分类或执行后的
supporting rationale。final audit 以 actual diff 分类并保留 `no_touch`、workspace boundary、
rename/ignored/volatile 诊断。完整性有效的旧 Scope Session 会自动归一到 v5；缺失 branch 时只有
HEAD 未漂移且 live branch 精确匹配才绑定，不要求用户重复确认，也不会把不确定 drift 写成成功。
无尾斜杠 `no_touch` 仍递归保护目录；Git stat-only 噪声不会冒充 actual diff；filesystem 空目录、
目录权限和 symlink retarget 同样可检测；Managed Workflow
的 ignored context/artifact 由独立完整性合同管理，不污染普通源码 Scope。
同一 audit phase 的 mode-bound workspace observation 只采集一次；current Session 不进入 legacy migration，verification
generated diff 的 reclassification 复用同一 canonical observation。volatile ignored tree 只做 Git
路径裁剪，显式 hard-boundary ignored content 仍计算内容 fingerprint，不能从优化中逃逸。
旧 Session 若没有显式 hard-boundary 内容指纹，不会用 mtime 猜测为安全；真实用户 `no_touch`
继续阻断，只有可证明并非用户硬约束的旧 hint 才能通过正常 Scope contract update 移除。
只读诊断明确区分 active、stale、closed、legacy、corrupt、foreign-task 与 same-task-resume；仅存活的
写 lease 阻断新任务，诊断不删除用户状态，也不把 stale/legacy 永久当作冲突。
Policy 允许普通项目内 shell/test/build/browser/knowledge/context 动作；destructive target
parser、secret、未请求 production/payment/irreversible external/repository-external/publish 与用户
readonly/freeze 仍是确定性边界。Verification 使用真实命令与最终稳定 diff；标准 exit-code
oracle、足够的截断摘要和可解释的验证生成变化可以 PASS，不再依赖一次性 opaque Host admission。
高风险 Router 结果只表示 `needs_policy_decision`；在 Policy 返回结构化 allow 前不授予普通高风险写入。
当前 user message 明确要求 commit/push 时，Router 只提出动作请求；Host 将真实消息绑定到同进程
`AuthorizationContext`，canonical Policy allow 后直达原生 Git。caller boolean、task intent、引用/只读
讨论和否定语句都不能伪造授权，也不会为发布新增 Verification/Scope/review 生命周期。
本地 process lifecycle 由 Execution Adapter 的 trusted task-owned process registry 管理，不进入
Policy serialized request；无 live registry identity 的进程不能因 caller boolean 或记录文件而被停止。
旧 command guard、普通 reviewer 与独立 review 报告 facade 已移除；Policy 是唯一动作授权判定，
Verification Gate 是唯一完成判定，底层 helper 不形成重复控制层。

### Managed Workflow 与恢复

通用最近三次 Session Store 不提供 task id、CAS/resume、lease、ownership 或 workflow state，不触发
Managed admission。显式或确需跨会话/有界恢复/长期正式 ownership 或持续写入协调的任务，admission 后才创建 project-local
snapshot 与 artifact。Runtime 保留 CAS、lease/path conflict、failure fingerprint、unknown
outcome reconciliation、worker identity、artifact links 和结构化预算。Managed 执行必须先注册可信 Wizard
workflow decision 与同进程 Policy 授权对象，再建立覆盖身份、范围、执行、验证、完成条件、证据和预算的
完整 binding；普通 JSON/CLI 只能分类，不能取得执行权限。缺省宿主预算仅在该可信路径由 runtime 自采
真实 UTC 后物化，恢复只复用已签名状态中的原 envelope；耗尽时得到 `replan_required`，不会伪装成 pass。
当前没有真实 Host adapter 将用户显式预算绑定为 hard stop，因此该语义仍是未接入能力。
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
运行产物完整性检查或 Verification Gate 结果。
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
它保留源码、route、component、dependency、test candidate 和影响图谱，并可接收 Graphify、CodeGraph
与 code-review-graph 的候选结果，但外部工具不能直接写入 Code Map。Business Map 保留页面、控件、
业务语义、导航路径、结构化手工测试映射、采用建议和冲突，并独占正式代码业务关系的采用决定；静态
候选与未经核验的信息明确标为未验证。
Wizard 可为有实质变化的任务创建轻量增量初始图，并通过唯一 PROMOTE 流程晋升。用户明确初始化或更新
Business Map 时，工具自动选择项目配置和默认根目录，创建缺失的最小词汇、关系图与投影文件。两张地图
只在显式调用、领域复合触发词或开发任务结束后的增量路径加载；普通任务启动时不加载。

Business Map 支持从空目录建立、增量维护、候选晋升、冲突保留和事务式发布。轻量事务可在暂存、发布或
页面生成附近崩溃后安全重试，不引入 Workflow Runtime。PROJECT 只从已经提交到知识库的当前快照生成
页面、覆盖情况与轻量 `CONTEXT.md`；空 Map 不生成投影，人工修改和陈旧投影会被检查出来。

Code Map、Business Map 与 Business Knowledge 的 copy 安装依赖 Wizard 持有的 canonical Graph IR；根安装
先由统一 Provider Manager（Provider 安装事务管理器）准备并核验 Graphify、code-review-graph、CodeGraph、Archify、xerj 和 Moli，再安装版本
注册表中的 13 个公开 Skill。任一必需 Provider 失败时不修改公开 Skill；Provider 提交后若 Skill 安装或
交叉核对失败，则恢复本次安装前的 Provider、运行清单和 Skill 组合。

用户可通过 Windows 的 `install.bat`、`uninstall.bat`，或 macOS/Linux 的 `install.sh`、
`uninstall.sh` 安装、卸载本工程。卸载可先预览范围，再移除指定安装根的技能和归属明确的配套
软件；默认处理当前用户安装，支持查找当前用户多个技能根中的旧版本。源码、其他技能和共享
工具保持不变，之后可重新执行标准安装。

离线使用者可以先把平面下载目录导入 SHA-256 内容寻址缓存，再用 `cache-status` 查看空间与去重结果、
用 `cache-verify` 核对当前激活锁、用 `cache-prune` 回收连续受控换代中已证明归属且没有活动引用的
退休对象。缓存操作租约（跨进程互斥凭据）和双槽状态记录支持串行执行与异常续作；活动对象、未知对象、
身份不符或被替换的对象保持不动。标准离线安装只读取
完整有效的缓存，缺项或身份不符时不会联网补齐。Graphify、code-review-graph 和 CodeGraph 使用短
物理目录降低 Windows 路径风险；Windows 深路径实装回执的安装期预算最长为 286 字符，提交后
受管树实测最长为 266 字符，前置检查超过 288 字符的互操作上限时会在写入前提示改用更短的 Skill 安装根。

Entity 使用 `namespace+type+canonical_key` 稳定复用，同 key 的 hardware/software identity 不合并。
Ontology predicate semantics 区分 single 与 multi，并结合 valid_from/valid_to 判断冲突；多值事实默认安全
共存，single 同期异值进入 Conflict 而不选 winner。Machine-readable Candidate action contract 决定各 record
type 的 transition，defer/reject/update-missing/conflict 不得降级为普通 fact；duplicate decision 反映 canonical
review/conflict/stale 状态。Candidate Pack 绑定稳定 target KB identity，目录移动不改变身份，KB-A Pack 不能
写入 KB-B。

Business Map Coverage 按每个 Entity/Business Scope Object 报告 identity、definition、purpose、relationships、
business_rules、workflow、inputs_outputs、constraints 与 verification 的具体状态，并给出汇总结果和
`business_scope` 缺口；它不与 Business Knowledge Coverage 合并。BUILD/PROMOTE 分开报告执行状态与知识
完整度；结构和事务成功但内容不完整时仍明确为 partial。

Business Knowledge 不复制 Business Map 或 Code Map。它把 Project Business Truth（Business Map）
作为强制只读前置，联网补充 External Domain Knowledge，并按覆盖范围、冲突、时态、新鲜度和 L0–L4
完整度判断知识能否用于业务正确性 Review。Business Map 节点不再机械地一对一建页：需要独立复核的
实体可成为专题，概念、对象和子步骤作为辅助内容；领域目录优先复用 Business Map 层级，否则只生成
派生导航元数据。

输出默认位于调用时 cwd 的 `business-knowledge/`：JSON/JSONL 与统一 Graph IR 保存结构化知识，静态
HTML 提供可离线浏览和搜索的技术文章，并仅在真实关系或流程需要时投影 inline SVG。更新操作根据实体、
关系、新鲜度、缺口和冲突返回下一轮研究任务。研究结论只生成 Business Map 采用建议，不直接修改
Business Map；没有有效 Business Map 或真实 Web 能力时明确失败，不使用模型记忆填补缺口。
默认 Reader 页面只呈现业务结论、解释、限制、可读链接和必要 freshness；Reviewer/Agent 页面保留完整
复核字段。两个入口从同一 normalized model 生成并使用独立搜索索引，不复制 facts。
公开命令每次运行都分别报告 `process_success`、`knowledge_status`、覆盖、时效、缺口和冲突；命令正常
或离线页面生成成功不等于知识完整。只有目标层级达到、覆盖非零、全部 Topic 时效明确为 `current`、
没有任何知识缺口且没有未解决冲突时，才会报告知识完整；普通业务缺口保持成功退出并报告 partial。

两个 Map 共享内部 `wuyong-graph-ir/v1` 关系投影，Business Knowledge 直接复用该合同且不修改 Graph core。Code Map 可将 legacy 图谱和
Python AST/regex candidate 适配为稳定实体；Business Map 投影 identity、alias、same_as、conflict、
temporal/supersession，并连接业务行为、
Feature、Business Object、UI/Device 与 Code/API/DB/Test 节点。Graph IR 是离线 JSON/JSONL + SQLite
索引和 deterministic query 的可重建交换层，不替代领域事实源，也不包含 GraphRAG、embedding 或外部
Graph DB。普通 Direct 小任务不加载 Code Map、Business Map、Business Knowledge 或 Graph IR。
显式 Business `canonical_key` 是跨 revision entity identity 来源；legacy ID 改名只改变兼容投影，
不改变 stable node/alias/relation identity。相同 namespace/type/canonical key 的多条 legacy 主张
确定性冲突而非 last-write-wins。增量 revision 可在同一批次加入新信息和引用它的业务事实，但不会
因此改变任务验收权限。

### Artifact、Knowledge 与 Correction

每次激活的 Session Store 只保存 bounded operational summary、实际中间文件的 SHA-256/大小/基础
secret-scan manifest 与链接；它不是 Artifact Provenance claim contract，也不自动生成长期知识。

raw logs、trace、截图、录屏、JSON 和二进制进入 Artifact；Context 只保存摘要、manifest、
handoff 和 links。anchored read 将路径、对象/祖先 identity、size 与 SHA-256 绑定；真实 bytes secret
scan 不能被调用方自报绕过。仓库当前没有 restricted adapter，因此受限材料固定 fail closed。
稳定知识先以带 material rationale 的 proposal 表达，区分
`verified|assumption|not_knowledge` 并保留依据与 residual risk。Correction 只在显式纠错、
重复错误、稳定项目 gotcha 或用户要求时 proposal；不对每个失败反思或自动写长期规则。

### 外部与宿主能力

浏览器任务优先使用受管 Moli 的 fetch 与 CDP；明确指定的浏览器和已有登录态走已授权宿主浏览器，
Moli 不可用或不支持目标功能时先报告原因再回退。credential 原文不进入仓库或运行结果，
OpenTest/AutoTest 仍禁止由浏览器启动。内部
execution adapter 对命令做参数级限制、timeout、截断、task-owned process identity、
artifact 捕获、unknown outcome 与 redaction。宿主无 delegation 时自动单 Agent，不阻断。
Diagram Designer 对明确绘图意图默认通过 `run_bundled_archify.py` 调用 Archify。Archify 是采用
Apache-2.0 许可证的第三方图形引擎；统一 Provider Manager 按激活锁安装并核对 3.2.0 固定提交，Provider
Hub 只解析受管理运行位置并调用公开命令行接口，不导入或修改上游内部实现。DiagramSpec 校验、修改
和旧本地渲染器仅作内部检查或明确兼容工具。Archify 不注册为公开 Skill，也不进入 Mouse Skill 路由。

Graphify 负责从代码和项目资料提取候选；code-review-graph 负责差异影响、受影响流程和测试缺口候选；
CodeGraph 负责精确符号、调用关系和影响查询；Archify 负责图形校验与交付。四者都安装在 Mouse Skill
管理的隔离目录中，不安装上游 Skill、模型上下文协议（MCP）配置、Git Hook（提交钩子）或后台进程，也不修改全局 Python、Node.js、npm、
`PATH` 或 Shell 配置。普通任务不自动安装或升级；缺失时按实际能力诚实降级。

历史 `external_dependency_bootstrap.py` 调用继续可用，但只转发到 Provider Manager 和静态旧依赖适配器；
CLI-Anything、六个外部 Provider 与公开 Skill 的正式认领和失败恢复属于同一次事务。
仓库提供 Windows、Ubuntu、macOS 的 GitHub Actions 端到端执行入口；在托管运行器实际完成前，这项
能力只表示可以触发跨平台验证，不表示三个系统已经通过。每个平台在安装前后还会用独立只读探针
比较全局包、PATH、用户配置、Git Hook 和 Provider 相关残留进程，避免只依赖安装器自行填写的无副作用声明。

## 业务对象

| 对象 | 所有者 | 说明 |
| --- | --- | --- |
| Scope Session | Scope drift detector | workspace mode、Git branch/HEAD 或 filesystem baseline states、preexisting dirty、actual task diff、no-touch |
| Wizard Session Archive | Wizard Session Store | 每次激活的 bounded context/artifact pair、marker、manifest、checkpoint/final 状态与 newest-three retention；无恢复或完成权限 |
| Policy Decision | Policy Enforcer | action taxonomy 与确定性三态结果 |
| Verification Result | Verification Gate | command、oracle、output、acceptance 与 scope 的任务验收结果 |
| Current Snapshot | Task Context | project-local 单快照；历史 revision/digest 作为 CAS 基线，并与当前 canonical workflow state 分离绑定 |
| Workflow State | Workflow Runtime | work units、recovery、reconciliation、ownership |
| 运行产物清单 | 运行产物管理 | 安全路径、anchored identity、hash、size 与 secret scan |
| DiagramSpec / 图形检查报告 | Diagram Designer | 既有图形规格的节点、边、端口、布局、稳定 ID 与确定性检查结果 |
| Provider 运行组合 | Provider Manager / Provider Hub | 六个激活版本、隔离运行目录、健康状态和安装回执；普通任务只解析，不自动安装或升级 |
| Archify 运行位置 | Diagram Designer | 受管理运行清单、兼容旧安装位置，或受管理安装完全缺失时的显式开发覆盖；使用前必须通过身份和完整性检查 |
| 图形产物 | Diagram Designer / Archify | 新图默认由 Archify 交付的 HTML 及引擎实际支持的其他格式；明确兼容既有 DiagramSpec 时才使用旧本地渲染器；产物不拥有业务事实或整个任务的完成状态 |
| Code Graph | Code Map | 节点、边、证据、置信度、影响/行为查询 |
| Project Business Truth | Business Map | 项目的 Product、Feature、Behavior、Scenario 与领域关系 |
| External Domain Knowledge | Business Knowledge | 行业规则、不变量、失败边界、验收、冲突、时态与 freshness |
| Review Knowledge Pack | Business Knowledge | 按 Business Map entity 查询的业务正确性审查输入；由结构化事实层生成 |
| 审查运行与问题发现（Review Run / Finding） | Code Review | DELTA、FULL、TARGETED 的范围、覆盖率、待核查问题、验证状态、未覆盖区域和剩余风险 |
| 项目联合投影 | Code Map + Business Map + Architecture | 可重建的代码、业务与架构联合查询视图；不是第三套事实库，也无任务完成权限 |
| Agent Map Context | Wizard agent-context runtime | 按 task/assignment、token budget 与 touched/symbol/route/intent/acceptance 等多信号排序裁剪的临时只读 projection；无持久化和事实所有权 |
| Legacy Normalization | Wizard | telemetry-free alias 到 preference/modifier 的无状态转换 |

## 成功与失败边界

成功需要风险相关的真实命令/oracle、最终 actual diff 与 scope compliance 支持；形式化 mapping
只在能增加行为变更证据时要求。
状态只能是 `pass|partial|blocked|unverified|waived_by_user`；waiver、worker 报告、缓存、计划或
无 oracle 的任意命令不能冒充 pass；项目标准 test/lint/typecheck/build 的 exit code 合同本身是合法 oracle。

安全能力不可因模型增强删除：workspace baseline、no-touch、workspace boundary、credential/production/
irreversible/publish 边界、CAS、lease、failure fingerprint、unknown outcome、artifact
integrity 均必须由确定性实现或外部 adapter 支撑。

Provider 返回成功、风险分数较高或图谱已建立，都不能单独证明审查问题已验证或任务已完成。Provider
缺失或数据过期时，可以保留内建分析和模型原生读代码能力，但必须报告不可用能力、实际覆盖、未审
区域和剩余风险；Archify 不可用时，新图应明确失败，不能静默切换旧渲染器后声称成功。

## 当前验证缺口

- 当前 Windows 主机可运行 Windows snapshot 与静态 fixture；POSIX 专项行为需由 Linux/macOS
  环境实际执行，不能把 Windows 上的 skip 写成 pass。
- SafeNet 受保护健康检查镜像没有仓内合法物化器；权威 `.source` 与 sidecar 固定摘要不一致时，Windows
  正式 full 必须在测试前失败并阻断，不能把平台投影单元测试冒充为正式 full 已执行。
- 浏览器、生产系统和 credential-sensitive 外部动作仍依赖真实宿主授权与可用 adapter。
- Archify 3.2.0 的本地 Provider 合同只登记五类新图、架构差异比较及其公开命令；超出合同的图形类型、格式或视觉能力
  必须明确标为阻断或未验证，不能伪造产物或通过结果，也不能静默改用旧本地渲染器。
- Archify 默认只从受管理运行清单解析。旧 `.wuyong-third-party/archify` 位置在兼容周期内仍须通过
  身份核对；受管理候选半安装、版本不一致、缺少回执或入口身份不符时直接报告不可用，不能改用全局
  `PATH` 掩盖。所有允许来源均不可用、Node.js 低于 18 或能力不兼容时，新图明确阻断。
- Graphify、code-review-graph 或 CodeGraph 的真实语言覆盖与项目适配取决于固定版本能力；缺失、不支持、
  超时、截断或索引过期时只能降低相应工程理解、关联或代码审查覆盖，不能补造完整分析结果。
- 受限材料当前没有平台 adapter，运行产物管理会明确阻断，而不是把 SKIP 或调用方自报 redaction 写成 PASS。
- 静态代码或业务图谱只能说明结构，不自动证明运行时业务行为。

## 更新触发器

公开入口、可安装数量、模型可发现性、用户场景、代码审查模式、绘图类型、内部能力边界、成功/失败状态、
持久化与恢复语义、Code/Business Map/Business Knowledge 归属、Provider 适配或重要验证缺口变化时，
同一提交更新本文件和 CHANGELOG。

## 简明技术中文文稿

用户可独立调用 `wuyong-simplified-technical-chinese`，Wizard 在中文技术文稿撰写或改写时按需接入。
规范、词表与只读 checker 随 Skill 分发，脱离上游 checkout 也能检查文件或标准输入。
改写保留事实、代码、数字、条件与不确定性，词法提示不代替语义核对；`--strict` 只改变“必须”级提示的退出码。
维护者可以从本地上游 Git checkout 核对并同步升级；固定来源与双许可证署名随版本保存。


## 当前外部技能与实际产物

用户通过 Wizard 使用完整中英文改稿／标注／审读、Lieflat 检测与对照报告、真实图片生成／编辑、简明技术中文只读检查、45 类图形设计合同和实际导入／导出、自有 CLI harness 开发。现役 8 来源已分别固定版本、提交／制品摘要、合入文件与实际执行入口，历史 Skill 不纳入升级整合。

结构、阶段与完整性检查不证明语义正确或文风收益；图像效果需要实际查看。只有实际运行的类型／后端算已验证；付费 API、生产安全审计及未运行的平台／图类型保留各自 unverified 边界。
