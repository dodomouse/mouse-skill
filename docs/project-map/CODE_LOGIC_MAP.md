# 代码逻辑地图

## 外部更新与固定执行

显式更新任务先核对官方来源、完整 diff 与许可，再同步来源、安装锁、运行身份和相关行为测试。
普通任务和安装继续使用固定身份。Graphify 0.9.106 的 Python 范围为 `>=3.10 <3.15`，
冻结依赖使用 pypdf 6.21.4，受审查的代码与文档桥接身份同时更新。
Archify 的源码修订和 CLI-Anything 的资源修订可能变化而包版本不变，因此安装与解析仍核对完整提交和摘要。
CLI-Anything 外置 Codex Skill 仍固定正式发布 v0.4.0；未变的外置 payload 不更换安装回执身份。
XERJ rc.101 的公开标签不能代表含私有组件的完整二进制来源，且数据格式升级为单向；现役保持 rc.100。


## Moli 浏览器执行

标准安装按六平台固定归档、提交及可执行文件摘要核对 Moli 1.1.23，保留发行许可证与资源；
四、五工具历史组合均可升级到六工具组合。`browser_plan` 优先选择受管 Moli，显式浏览器和已有登录态优先。
浏览器入口执行有界 fetch 或任务自有的回环 CDP 会话，使用临时 profile、目录句柄保护和进程树清理；
清理无法核实时保留现场。缺失、失败或协议不支持时报告并回退已授权宿主，不自动联网补装或升级。

本地图描述当前稳定的执行、授权、持久化和验证流。字段级合同以对应 schema、脚本与测试为准。

## xerj 本地检索

根安装事务从固定发行包安装 xerj，并核对平台、架构、摘要、版本与运行入口。
Wizard 的 `local_search_plan` 为相关工程分析、实现、故障定位和审查选择本地检索。
运行包只使用受管二进制；索引受工作区、任务范围和预算约束。它托管本次本地服务并负责关闭。
否定意图与无关任务不触发。不可用、超时或索引不完整时明确报告，并允许回退原生搜索。
搜索结果只提供候选位置，不直接晋升为地图事实、缺陷结论或验收通过。
旧四工具或五工具组合可升级为六工具组合；安装失败恢复保留原组合。显式历史回滚不跨越这次 Provider 集合变化，请求会在写入前拒绝执行。
旧四工具缓存按原代身份链核对后可生成新缓存。卸载识别完整的四、五或六工具组合，仍逐项核对载荷归属。

## 主生命周期

```mermaid
flowchart LR
    R[用户请求] --> I[Instruction Analysis]
    I --> SS[Start paired Wizard Session Store]
    SS --> K[Risk Classification]
    K --> A[Authorization Boundary]
    A --> S[Record mode-bound workspace baseline]
    S --> D{Managed runtime needed?}
    D -->|no| N[Native Direct Execution]
    N -. task relevant .-> X[Bounded read-only Agent Map Context]
    X --> T[Single agent or temporary host delegation]
    N --> T
    D -->|yes| M[Workflow Admission]
    M -->|control-only| Z[zero Managed-state no-op]
    M -->|blocked| B[blocked + zero Managed-state write]
    M -->|admitted| W[Workflow Runtime]
    W --> C[Task Context]
    W --> P[Artifact Provenance]
    T --> V[Verification Gate]
    W --> V
    Z --> SF[Finish Wizard session]
    B --> SF
    V --> SF
    SF --> F[Final Reporting]
```

Wizard 只承担 Instruction Analysis、Risk Classification、Authorization Boundary、Optional
Runtime Admission、Verification Gate、Final Reporting。模型原生完成普通理解、计划、实现、
调试和轻量自检。

Architecture route 在同一生命周期内按需加载 `wuyong-architecture` 的一个或多个 operation reference：Business Map 提供业务事实，Code Map 提供当前实现事实，Architecture 维护目标边界、允许依赖、current/target/delta 与 ADR；它不自动准入 Managed Workflow，也不取得 Verification PASS 权限。

## Direct Execution

Instruction Analysis 的方案讨论以事实核验为先：用户判断只作为待核验判断；Agent 必须报告重要反例、成本与更优替代方案。允许有依据地同意，但禁止谄媚、迎合式同意和无依据赞美；挑战前提不改变用户目标或授权边界。

当技术争议影响决策、同一前提下两种修法均失败、同类纠正反复出现、验证入口不同、外部结果未知或需比较成效时，按需读取 [证据核对](../../wuyong-task-wizard/references/evidence-checks.md)。主代理复核助手的关键结论，明确证据覆盖的入口、条件与缺口。外部操作结果不明时先只读对账。以上条件不创建新状态，不改变 Verification Gate 的判定权。

默认路径：

```text
理解目标 -> start session pair -> 记录 workspace baseline -> 可选只读 Map Context -> 原生执行必要修改/重要边界 checkpoint -> 最终 Diff 分类 -> 真实验证 -> finish session -> 简短报告
```

每次激活都在工作目录创建
`codex_context/wizard-sessions/<session_id>` 与
`codex_artifact/wizard-sessions/<session_id>` pair，保存 bounded operational summary、artifact files
及其 manifest。每个节点完成后，Host 自动调用 `node-complete` 保存节点进度和摘要，再进入下一节点。
Context 默认每任务 10 MiB，实际文件字节计入容量；超限裁剪最早记录并报告数量，始终保留最新状态。
完整性有效的 v1 状态只在下一次显式 checkpoint 升级为 v2，普通查询不迁移。
Store 按 immutable `created_at+session_id` 保留最新 3 组已验证 pair，且只删除 marker
完整匹配的自身目录。损坏、不完整或无法验证的历史会话和 pending prune 原样保留，返回
`history_warnings` 并排除轮换计数，不阻断新会话或健康当前会话；旧布局和 Managed canonical state
不猜测删除。当前持久化、根/锁安全及实际清理失败由 CLI 返回 `degraded`、`persistence_status: unavailable`、
`task_execution: continue` 和原始错误（退出码 0）；宿主停用本任务 Store 调用和 artifact 写入，继续已授权
工程执行，不重试初始化或补调 finish，不覆盖 Gate 结果。Scope、Policy、Verification、Managed canonical
持久化约束不变。Store 与 Scope 原子写入保留目标扩展名，避免 Windows 扩展名过滤层跨虚拟卷替换错误；不使用覆盖复制。
清理预检只读检查候选树，执行前重核候选身份；Context 禁止 secret、raw payload 和私有思维链。

Direct 不创建 task id、Managed snapshot、runtime ledger、worktree 或完整计划；不加载 Workflow
Runtime、Task Context、Habit、Correction 或 Knowledge Module。普通 direct route 的启动 references
与 routed modules 仍为 0，只有未注册 Session Store 产生 bounded archive。Scope 只在开始记录
baseline、在结束审计 actual diff；它不侵入普通编码循环。验证按变更风险选择 targeted 或 full。
Agent Map Context 不加载完整 Skill 或 Map：route engine 只产生 task-scoped read-only plan，当前由
Wizard/Host 显式调用 runtime 并消费 stdout，不虚报隐式自动 consumer。runtime 按主 Agent/helper 自己的
selector 从已有 projection 裁剪 stdout；canonical source adapter 仅对 Code Map 按 touched file、symbol/module、route、
task intent、acceptance 与 dependency 等独立信号累计相关性，重叠词组只计一次，并保留原有依赖邻居扩展。
helper 额外绑定 assignment、agent identity 与 selector digest，
包绑定 source revision/digest、freshness、
coverage、预算、shown/total、truncation 与 gap。它不写任何目录，不触发 BUILD/refresh/research；
missing/stale/partial/blind/truncated 均不能解释为事实不存在。
Diagram Capability 不是普通 route 的启动依赖；只有明确 diagram intent 命中时才按需加载和探测
外部 engine。

路由仅在判断机械小改时剥离一次行首独立的 `$wuyong-task-wizard`、`/wuyong-task-wizard` 或
`@wuyong-task-wizard`。Policy 仍检查原文。每次路由只选择一次 Map 来源，供上下文和本地检索计划共用。

Direct 可以使用宿主原生 temporary subagents，但不因此进入 Managed Workflow。非 trivial Direct 任务在
initial scope 后默认请求 1 个 helper（`nontrivial_default_helper`，已存活 helper 计入，纯串行实现用只读
影响面/验证 helper 满足），Skill 指令本身构成宿主所需的明确 subagent 授权；trivial 任务和用户显式要求
单 Agent（`single_agent_requested`）时不设默认。更多 helper 仍由独立调查、独立验证、用户明确要求的
独立复核、多个无共享写冲突的 work unit 或用户明确要求多 Agent 触发；Route 剥离双引号、单引号与中文引号
（撇号不受影响）后按标点切子句，将中英文偏好投影为 `parallelism.agent_preference`
（`none|single-agent|multi-agent|hard-real-parallel|conflicting|unclear`）：整句/句尾拒绝或句首单 Agent
指令为退出；停用、禁用、弃用、关闭、跳过、停止、取消等否定动词只在子句开头接 agent 名词时算退出
（`_ZH_NEGATING_VERB_DIRECTIVE_PATTERN`），句中出现（“支持禁用子 agent”）是任务主题；未被否定的动词接
agent 名词为请求，否定动词（及挂起、英文 stop/quit）只在紧贴请求前（可隔再/继续/掉/去）时吞掉该请求
（`_ADJACENT_NEGATING_VERB_PATTERN`），因此“停止使用 helper”为 `single-agent`、“跳过测试用多 agent 修复”
为 `multi-agent`；否定词在前的双重否定（“不要关闭子 agent”）不算退出。主题词、“启用子 agent 后”等时间描述
与 helper 固定短语词边界外的标识符（reuse、`helper_runner`）不算；硬性真实并行按剥离引号后的文本判断，
只有紧贴其前的否定（“不必”“不是”“not”）使其不计，且不参与冲突判定。同一消息既拒绝又请求为
`conflicting`，仅出现带否定或单 agent 字样、且后面不接“的”等描述词的委派名词为
`unclear`，二者不置 `single_agent_requested`、不产生 `explicit-user-request`，并置
`preference_model_judgment_required` 交模型按用户最新、最明确的指令判断；单 Agent 或 `conflicting` 时
helper 词不使 `explicit_hint` 为 true。退出时强制评审降为 self-review
（`review_self_fallback_due_to_opt_out`，用户明确要求独立审查除外），不推断完整工作 DAG。宿主
`available|unavailable|unknown` capability 与是否需要协作分别表达；没有
真实 delegation 能力时普通 Direct 任务安全回退单 Agent，不因形式上的 helper 缺失而阻断。
只有 capacity 内已 requested 且 Host 已观察到的 helper 才在真实 consumer edge 成为 wait target，未请求、
unavailable 或 spawn failure 不制造等待，也不设置全局 barrier。首轮新 surface 与 verification 阶段可按
真实需要再次 fan-out。分离写路径和无资源冲突验证可并行；共享写
路径或精确 `resource_conflict_writer_ids` 仅串行相关 writer，readonly helper 与不冲突 writer 继续；unknown、readonly 或重复 resource-conflict ID fail closed。结果定义所必需的依赖及冲突资源串行。主 Agent 只做一次
repo inventory/相关子图查询并分片 context，worker 输出保持紧凑，最终仍只有一个 canonical Git
observation、FinalScopeAudit 和 Verification Gate。Direct telemetry 只在当前任务内存中记录 ephemeral
parallel-opportunity decision、spawn request、Host observation/fallback reason，并聚合 assignment 起止、overlap 和
discovery/git 操作计数；request 与 observation 分离，caller interval 仅为 contract observation，只有既有
native Host evidence 能验证 activation。worker discovery observation 可关联 assignment 和 runtime/spawn
identity。该 telemetry 不调度、不持久化；overlap 只作为 concurrency metric，不冒充真实 Codex A/B speedup。
整个 Wizard task tree 同时最多 5 个 agents，Main 占 1 个，Direct helper、Managed worker、verification
helper 与 nested spawn 共用剩余 4 个 slots。Route/activation 每次请求都扣除 Host-observed live total；
Workflow Runtime 在 CAS 锁内把 `ready|dispatched|reattached|partial|unknown_outcome|stale` 计作 reservation，
最多补足 4 个 workers。Host 在真实 spawn 前仍需原子执行 task-tree 总上限，单批 clamp 不能替代该检查。

Final Reporting 在 Implementation、Verification、Knowledge Accumulation、Final Scope Audit、已授权的
commit/push 以及 Session Store `finish` 全部结束后才读取 Host OS local clock。所有最终状态与 readonly 任务都以
`系统时间：YYYY-MM-DD HH:MM:SS ±HH:MM` 作为用户可见最后一行；读取失败如实输出 `unavailable`，
不改变产品任务 Verification 状态，且该行之后不得再输出内容。

## 文章自然表达

文字输出默认应用 `wuyong-less-ai-tone` 的表达约定；文章生成、技术说明、介绍文案和明确去 AI 味任务
由确定性路由按需发现该独立技能，可与简明技术中文组合，沿用同一 Wizard 生命周期。当前模型负责写作，
技能内 `scripts/natural_prose.py` 只读文稿，报告中文表达聚集及四类有语境限制的英文候选和精确位置。常用单词不直接构成错误，
引用、代码及显式事实段不作为表达改写目标；普通短对话不启动文稿工具，工程报告保留验收状态和风险。

`check` 的退出码 0 仅代表扫描完成，提示不构成诊断门禁；`compare` 按顺序核对字面保护，变化返回 1，
输入错误返回 2。修订保护通过仍保持 `semantic_preservation: unverified`，由模型对照来源复核否定、因果及
事实归属。工具不自动改文、不检测作者身份、不联网、不建立另一个 Session，最终完成权威仍为 Verification Gate。

较长中文成稿可按需调用 `wuyong-less-ai-tone/scripts/lieflat_check.py check|candidates`：
先核对固定上游检测源码身份，再对单篇严格 UTF-8 文稿执行有界只读诊断，代码、引文及事实锚点沿用本地保护。
脚本统计与语义候选分开；语义需当前模型对照判据复核，不能由候选数量推断作者身份或文稿质量。
上游的强制改前确认、命中清零和按固定衔接长度制造断裂均不进入当前执行链。

三份补充编辑材料由 `guides.lock.json` 固定审阅身份，默认仅按语言和任务需要加载原创参考。
英文候选与中文观察共用保护范围和发现数量预算；`compare` 额外冻结数值比较符、字面数量限定、
人次等计数单位及闭合的文首 YAML 元数据。它们只是可比较的字面保护，不验证事实归属、作者立场或完整语义。
`guide_sources.py verify` 不联网，也不声称远端版本或研究收益已经验证。

## Diagram Designer

公开 `$wuyong-task-wizard` 接收用户任务后，只有明确绘图意图（diagram intent）命中才按需加载
（lazy-load）`wuyong-diagram-designer`。稳定执行边界是：

```text
公开 Skill 指令
  -> 确定性绘图意图路由
  -> 内部模块注册表 -> Diagram Designer
       -> 新图默认入口 run_bundled_archify.py
          -> Provider Hub -> 经核对的 managed Archify
          -> Archify 公开命令行接口 -> 图形产物与验证结果
       -> 既有输入辅助：DiagramSpec（图形规格）校验 / 按稳定 ID 修改
          -> 仅明确兼容需求：旧本地渲染工具
  -> Verification Gate 结合任务级验收与事实作最终判断
```

否定绘图、普通 bugfix 与普通代码分析在 route 阶段返回，不加载 Diagram Module，也不创建图形
产物。命中后，新图默认进入 `run_bundled_archify.py`。`validate_diagram.py` 与
`patch_diagram.py` 只为既有 DiagramSpec 校验结构、布局或按稳定 ID 修改；`render_diagram.py` 仅在
任务明确要求兼容既有 DiagramSpec 时使用，不是新图后端。输入、输出和修改路径由当前任务授权
边界约束，这些内部工具不联网、不读取凭据、不自动安装依赖。

`run_bundled_archify.py` 默认调用 Provider Hub resolver，只接受同安装根 `provider-runtime.json`
指向的受管版本；回执、锁定版本、运行文件摘要或入口身份不一致时明确失败。旧
`.wuyong-third-party/archify` 在一个兼容周期内继续由相同 resolver 做完整性核对。只有 managed
candidate 完全不存在时，才允许显式且经过身份核对的开发覆盖；不搜索全局命令路径。验证完成后，入口以参数列表调用公开
命令行接口（CLI），不导入 Archify 内部模块，也不恢复已经退役的启动桥接、门面、适配器或旧
请求结果合同。

内容被篡改、软件包身份或版本不兼容、命令入口逃逸、进程非零退出或返回无效结果都必须明确失败，
不得通过本地渲染路径掩盖已经开始的 Archify 执行失败。图形检查成功只证明所选路径的图形产物满足
相应合同；图中的业务或代码事实、任务范围与整体完成状态仍由 Mouse Skill Verification Gate 判定。
图形 route 复用当前 Wizard session 的 artifact 目录，不额外创建 session；admitted Managed Workflow
才可另由现有 Workflow Runtime 保存 canonical 运行产物。Diagram Module 不拥有 task state 或 PASS 权限。

## Scope drift detector

当前 semantics v4 在 Session 创建时固化 `Task Scope Kernel`：primary goal/output、用户 Acceptance、
non-goals、用户约束和 explicit no-touch 共同参与 kernel digest，普通 `update-session` 不能改写。
Agent 只能追加有来源的 derived acceptance 和更新 advisory execution hints。`required_support` 必须有
可验证的 live code、compiler/test/runtime、schema/generated dependency 或当前 graph edge；
自由文本 rationale 不能升级无关文件。图谱缺失、陈旧或未验证时回退 live code/test/runtime 调查，
不会阻断普通任务。Acceptance 与验证完成且无 Scope/current-goal blocker 后，Session 给出 completion
stop 并关闭；后续发现只进入 follow-up findings，不继续 side quest，也不新增用户确认。
`code_reference` 只在声明的 exact line/span 内验证 relation 与 file/symbol target；Python 的
calls/imports 优先用 AST 节点及行界证明，其他语言使用有界、relation-specific 文本证据，不再全文搜索。
Verification/Acceptance 缺失时 action=verify 且先停止继续写；明确失败时 action=
fix_from_verification_evidence，允许在同一 Kernel 和真实失败证据内修复后重验。

首次写入前自动识别 workspace mode 并建立 task-local Scope Session。Git worktree 从真实 `-z`
状态记录 branch/HEAD、任务前 staged/unstaged/untracked/ignored 与 preexisting dirty file states；
普通目录（包括 unborn Git worktree）绑定 exact workspace/Git toplevel，并递归记录 file、symlink、
directory 的 content/type/mode baseline。两种模式都记录初始 expected hints、workspace root 与
`no_touch`。任务开始时的整个工作区就是 authoritative workspace；Dirty 本身没有阻断权。

一次完整 `WorkspaceObservation` 批量采集同一一致性时间点的 Git 或 filesystem 事实和 request-local FileState；
分类、mapping、no-touch 与 FinalScopeAudit 纯消费该对象。Direct write 路径在 create 与 final 各采集
一次；Verification 在命令前后（以及 generated mutation 的 stability 点）仍采集不同一致性时点，
但同一 diff 的 reclassification 不重新 observation。Clean tracked tree 以 Git HEAD 为
baseline，不在 task start 全量内容 SHA；ignored 枚举先排除 build/cache/coverage/tmp、
`codex_context`/`codex_artifact` 等 volatile roots，但显式 no-touch ignored root 仍 fingerprint。
普通目录没有 ignore 语义，除 VCS metadata 与 Wizard 自有 `codex_context`/`codex_artifact` 外均进入
递归证据；VCS metadata 与 hard boundary 相交时 fail closed，自有 runtime root 与 hard boundary
相交时穿透扫描。目录 baseline 保留空目录和 mode；非空目录结构增删由 changed descendants 表达。

执行期间 expected paths、acceptance、supporting changes、verification plan 与 assumptions 可按
真实代码事实更新；同一仓库允许多个独立 Session。Direct Session 通过 Scope Drift Runtime 的
repository-scoped active-write lease 只序列化真正重叠的写路径；它不是 Workflow ownership、路径
ACL 或用户授权。已删除 Dirty waiver、逐文件/扩围授权 API、Material Expansion 人工 gate、change
budget hard block、写后 contract freeze 和 Decision receipt 绑定。

最终审计以 Session 绑定模式的 actual diff 为唯一 Changed File 事实源，自动生成
`requested_change|required_support|test_or_verification_support|generated_or_tool_output|unrelated_change`
分类。caller assertion、初始 expected count/root 与预先 Acceptance mapping 只作诊断；只有 repository
escape、明确 `no_touch`、用户 readonly/freeze 或无法解释的 unrelated change 阻断。same-branch
commit/HEAD/workspace drift 优先自动 reconciliation。Scope 仍是独立确定性实现，但不再回答
“这个文件现在允许不允许写”。force push 与 PR 创建由 Policy 核验各自的当前用户授权。

`phase=final` 只有在结果为 `in_scope` 时才关闭 Scope Session；blocked/unverified 结果保持 active，
允许修复缺失 mapping、工作区竞态或硬边界问题后继续使用同一 task-start baseline 复审。
有写入的完成链采用两阶段收口：Verification Runtime 先产生仅限同进程使用的 `pre_close`
回执，绑定 Session、Scope 合同、仓库、Task Kernel、最终修改摘要、验收矩阵与完整验证结果；
Scope 在 repository/session 锁内再次计算真实 Git 或 filesystem 修改摘要，匹配后才把 `status=closed` 和
`verified_completion_record` 同次原子写入。只有关闭记录重载或已校验持久化投影与回执完全匹配，
Verification Runtime 才向调用方保留最终 `pass`。普通字典、复制/反序列化对象、跨 Session 重放、
合同或修改摘要变化都不能关闭任务；管理性 close 只关闭生命周期，不产生已验证完成记录。
`close_scope_session_result` 将已持久化的规范关闭记录与派生索引清理警告分开返回；损坏的同仓库
Session 不会因此被改写，也不会把已经完成的管理性关闭误报为未知结果。

`no_touch`/excluded hard-boundary 项无论是否带尾斜杠都按 root 递归匹配。Git status 的
stat-only tracked 噪声只有在相对 baseline HEAD 存在内容 Diff 时才进入 actual changed files；
Managed Workflow 的 ignored `codex_context`/`codex_artifact` 由其独立完整性合同管理并从源码
Scope 的 volatile evidence 中排除，避免旧 baseline coverage 被误认成本任务源码修改。
Filesystem mode 直接对物理 entry 做 no-follow lstat/hash，NFC 投影冲突或不可无歧义表示的路径
fail closed；verification 无 Scope Session 时也比较完整 pre/post filesystem snapshot，不能把命令写入
伪装成 ephemeral read-only。

current v5 Session 走直接 shape/integrity fast load，不调用 legacy migration，也不为 load 重取 Git
repository identity。只有完整性有效的 pre-v5 Scope Session 进入 slow migration：旧合同按 allowlist 归一为 semantics v3，
退役 waiver/authorization/receipt/budget 字段被丢弃，旧 Dirty baseline 的 snapshot/patch hash 与
结构先校验，tracked patch fingerprint 继续相对原 baseline HEAD 复算，不能通过重抓当前工作树吞掉
任务修改。旧 Session 未记录 branch 时不根据相同 commit 猜测；它保持
`legacy_branch_unknown/unverified`，直到 `update-session` 在 HEAD 仍等于 baseline 且声明 branch
等于 live Git branch 时以 CAS 原子绑定。`head_reconciled=true` 只表示同分支 fast-forward；换分支、
divergent history 或 legacy branch unknown 均不声称已 reconciliation。
旧 snapshot 若整根裁剪了显式 hard-boundary volatile 内容且没有 task-start fingerprint，则保持
fail-closed；mtime 不能替代 `no_touch` 内容证据。仅非用户边界可通过正常 contract update 移除。

`diagnose-session` 只读区分 `active|stale|closed|legacy|corrupt|foreign-task|same-task-resume`，不删除、
重开或静默迁移文件。只有可证明仍存活的写 lease 阻断新任务；stale/legacy/corrupt 保留原字节并给出
确定性处理建议，完整性有效的 legacy Session 只在后续显式 load 时通过既有迁移路径升级。

## Policy

`wuyong-policy-enforcer` 统一处理 path、shell、git、browser、knowledge/context write、
credential、production、irreversible operation、publish 与 external cost，输出
`allow|block|needs_user_decision`。当前工程任务直接授权必要的项目内 file create/write/delete、
test/build/lint/typecheck/formatter/codegen、已有 branch switch、普通浏览器
click/type/hotkey/right-click、项目内 knowledge/context/artifact 写入；这些动作不得二次确认。

Router 只识别风险和所需能力：命中真实高风险后返回结构化 `needs_policy_decision`，在 Policy 尚未给出
`allow` 前，write/commit/push 默认权限全部为 false。Execution Adapter 只消费与当前 task identity、请求
摘要、能力和目标范围绑定的同进程可信 Policy 决策；reason 字符串或调用者自填 JSON 不能授予执行权限。

本地 process lifecycle 不进入 Policy serialized request 或判定输入。Execution Adapter 在同进程
trusted registry 中绑定 task identity、PID、OS creation identity、executable 与 command digest；
只有 live registry identity 匹配时才能观察或停止 task-owned process，已消费 record、caller boolean、
复制/伪造 JSON 与 PID reuse 都不能建立 ownership。终止无关进程必须由 Host 将当前明确用户请求
绑定到 canonical Policy true-risk authorization。

Windows 受控进程的后台存活判定枚举完整 Job 成员，用持有的进程句柄核对 Job 归属与即时
退出信号，再核对第二次完整列表中的成员均已证明退出；已退出成员从关联列表消失可以接受。
Job 关联计数本身不作为活后代证据。真实活成员直接拒绝，查询失败、新增或身份不明成员仍保守
报告存在后台进程，保持调用方的进程树收尾可达。枚举及重试有界，不增加等待宽限；既有终止树
与等待预算保持不变。

未请求的 commit/push/publish/new branch、仓库外写入、生产 mutation、payment/external cost、
不可逆 external mutation 与 unrelated destructive action 仍要求当前指令；force push 与 PR creation
分别要求当前用户明确授权，普通 push/publish 授权不能代替；raw secret export 永久 block。用户当前指令已明确要求某个高风险动作时，可信 task context
只证明该 current request，不再要求第二个 confirmation token。destructive target parser、broad
root/home/unknown target、repository escape、`no_touch` 与 task-owned process identity 仍确定性校验。
其中 destructive/path 边界由 Policy 校验，task-owned process identity 由 Execution Adapter 校验。
Policy 不能替代 Scope final diff 或 Verification。
旧 command guard lifecycle/facade 已删除；命令观察 adapter 只提供输入证据，不能另行决定授权、
closeout 或 publish。

## Managed Workflow Admission

最近三次通用 Wizard Session Store 不提供恢复、lease 或 ownership，因此不是 admission 信号。
只在用户显式要求 workflow/recovery/persistence、需要跨会话恢复、长期正式 work-unit ownership、
复杂 recovery 或多个持续写入 work units 的持久协调时 admission。普通 temporary host delegation
保持 Direct、零 Managed-state 写入。Managed 执行先由 `register_trusted_recovery_admission()` 复算 canonical Wizard
workflow decision，并用同进程 Policy `AuthorizationContext` 取得 allow；一次性注册绑定同一组
decision/intent/contract 对象及摘要。只有消费该注册后，runtime 才自采真实 UTC、物化有限的
`host_safety_default + pause_replan`，并建立覆盖 admission、Policy、范围、执行命令及摘要、验证、完成条件、
证据和预算的完整 binding。普通 JSON/CLI 只能得到不可执行分类，不能注册权限、提供 Host 时钟或拼装
可运行 binding。恢复从已签名 canonical state 复用原 envelope 和截止时间，不重新物化。
当前没有把真实用户显式预算授权绑定到 `user_explicit + hard_stop` 的 Host adapter；该 schema 分支尚不可达，
现有默认预算耗尽只得到 `replan_required`。预算耗尽不能伪装成 pass。

`control-only` 是成功零 Managed-state 写；`blocked|route-not-ok` 是失败零 Managed-state 写。只有
`contract-required|full-runtime` 且 `task_persistence_required=true` 时初始化项目级状态。

Workflow Runtime 只管理 persistence、bounded recovery、host-agent adapter、path conflict、
work-unit state、evidence ledger、snapshot binding 与 unknown-outcome reconciliation。work
unit 校验 dependencies、allowed paths、acceptance、verification、ownership 和 budget。共享写
路径串行；宿主没有 delegation 时回退单 Agent；worker 不 commit/push，其结果不是完成证据。
contract 与 work-unit path 只接受仓库相对 POSIX 路径。state 更新锁固定为
`workflow-state.json.update.lock`，校验 path/descriptor identity、reparse、regular-file、single-link
及 POSIX owner/mode，并以 30 秒有界非阻塞重试失败关闭。Worker result 通过 descriptor-bound
read 摄取；assignment/result 显式状态迁移禁止 terminal 后重开或覆盖，`partial` 只允许同一
identity 继续推进到一个最终结果，仍不具完成权。

需要持久工程决策轨迹时，Wizard/host 只在 admitted Managed Workflow 出现实质工程 Decision 后，
于 canonical owner mutation 提交且释放锁后按需调用 `internal-runtime/decision-graph` 的 managed
adapter；没有实质 Decision 时不创建图文件。模型只提交 Decision candidate、公开的
`rationale_summary`、结构化 `outcome` 与真实 basis references；确定性 runtime 生成稳定 ID、拒绝
思维过程字段、校验固定节点/关系矩阵与因果环，并把 canonical record/projection 路径加入既有
`artifact_links`。它不复制 work-unit/assignment/worker/verification 状态，也不新增任务或 Decision
生命周期。Runtime 不反向导入 adapter，也不从 assignment/result/reconciliation 的状态锁内回调图
写入；Artifact 与 Verification 关系只在各自 canonical owner 提交后增量同步。Managed adapter 先从
canonical WorkUnit result 与运行产物清单派生 Gate 验证执行对象；只有 Gate 自有的上下文与
单项验收收据可建立 `VERIFIED_BY`，单项验收状态与整体完成状态保持分离。

```text
canonical owners
      ↓ 只读引用
immutable Decision / relationship records
      ↓ deterministic rebuild
non-authoritative graph projection
```

因果查询将存储关系规范化为“原因 → 受影响对象”：`BASED_ON` 等依赖关系按 target→source，
`CAUSES|PRODUCED|VERIFIED_BY` 按 source→target。`trace` 可正反遍历；`impact` 只报告 direct/
transitive 影响并标记 projection review required，不修改其他 owner；`find_precedents` 只做结构化
候选生成，并明确区分 `planned_outcome`、WorkUnit/Artifact 规范引用与原样 Verification 结果。

## Snapshot 与 Resume

admitted workflow 将唯一 current snapshot 写入：

```text
codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

Task Context 使用 exclusive create 或 revision + full Markdown digest CAS，并通过 lease 或等价
保护限制并发 writer。snapshot 与 canonical workflow state 绑定 project/task/route/slice/
workflow/run/state path/state digest。current v4 的顶层 `snapshot.route` 必须与
`managed_workflow.route_id` 相等；该交叉不变量同时由保存、Markdown 解析和 Resume
validator fail closed 校验，不能用自洽重算的 snapshot checksum 绕过。失败保留旧 snapshot。

checkpoint 更新把既有 current snapshot 作为 historical CAS base：它的 schema/envelope、revision
和完整 Markdown digest 仍须校验，但 Workflow 合法推进后，不再错误要求历史 snapshot 的旧 state
hash 等于 live canonical state。driver 提供的新候选必须在写入前绑定当前 canonical state，原子替换后
再次按同一 current state 复验；错误 current state 或错误 revision/digest CAS 都在替换前失败且不改写旧快照。

checkpoint admission 直接消费 Wizard 的 current managed route：`execution_mode` 与
workflow/persistence/artifact 三个门槛确定执行模式，`required_route_skills` 绑定 Workflow
Runtime；准入后正常 project-local context/artifact checkpoint 自动允许，不做逐次 Policy 或用户
确认。进程内 object 只绑定 route/state/digest/CAS 完整性，不是用户 receipt。旧
`execution_decision`、`required_contract_fields`、`workflow_control_gate_status` 和顶层
authorization 副本不再是准入条件；完整工作边界由 admission v2 的 canonical
required/missing boundaries 校验。

POSIX 使用 anchored descriptor（中间祖先目录优先采用 `O_SEARCH | O_DIRECTORY | O_NOFOLLOW` 以兼容 macOS Seatbelt 沙箱对根外祖先目录的仅遍历权限，目标父目录使用 `O_RDONLY` 以持有 `flock`）、`O_NOFOLLOW`、flock 与 inode revalidation；Windows 使用
verified-parent handles、reparse rejection、named mutex 与 handle-based atomic replace。
缺少安全原语时 fail closed。Resume candidate discovery 安全读取轻量 snapshot metadata inventory；
存在 unfinished shortlist 时，completed history 不逐个完整加载 workflow state，只有 shortlist 和
最终选中项做 secure canonical validation；若所有候选都 completed，仍按候选验证必要 state。
候选可信度与 recency 分离：latest 只有在 workspace/branch/workflow/同语义信息明确时用于打破
平局；同仓同 branch 的不同业务目标无 dominance 时返回 ambiguity。Resume 只读校验 snapshot、state、binding 与 CAS metadata，再回到
Wizard；省略 task id 时按 explicit id > active valid lease matching workspace > current
workflow/run identity > branch/worktree match > latest valid incomplete 的 dominance 自动选择。
正常 HEAD、branch 与 dirty workspace drift 自动 reconciliation 并标记受影响验证；只有两个候选
同等可信且会产生不同业务结果时才询问，不产生第二套状态机。

恢复默认只加载 minimal bootstrap：原始运行材料只按 link 取用、额外上下文按需加载，完整 history
和全部 Skill 文档均不默认加载。

旧 `TASK_CONTEXT_ROOT/shared-memory` 的 JSONL、dedupe 与 HOT/WARM/COLD 投影不再初始化或召回；
canonical snapshot/resume links 由 Task Context 持有，运行产物完整性由专用组件维护，不保留第二套
context index、state machine 或 dedicated runner。

## Artifact 与 Knowledge

通用 Session Store 在每次激活中维护 bounded summary、artifact files 与基础 SHA-256/secret-scan
manifest；它不生成 claim-evidence、knowledge proposal、resume state 或完成权限。

运行产物管理在 admitted Managed Workflow 或显式 material proposal 时启用：

```text
raw log/trace/screenshot/video/JSON/binary -> ARTIFACT_ROOT
summary/manifest/handoff/links             -> CONTEXT_ROOT
```

它只接受 canonical repo/context/artifact roots 下的仓库相对 POSIX 安全路径，并校验 path、size、
object/ancestor identity、SHA-256 与 trace metadata。真实 bytes 的确定性 secret scan 不能由调用方
自报 redacted 绕过；仓库当前没有受限材料平台 adapter，因此此类输入固定 fail closed。普通任务不
自动沉淀长期知识；Correction 仅在用户明确纠错、同一错误重复、稳定项目 gotcha 或显式要求时生成
proposal，不能把一次失败升级为长期规则。

## Verification Gate

Gate 发现项目原生 test/lint/typecheck/build，记录命令、完整 exit code、output captured/
truncated、oracle type/status、风险相关测试、Changed File/Acceptance 检查，以及
final actual diff 的 scope compliance。状态只允许：

```text
pass | partial | blocked | unverified | waived_by_user
```

对项目标准 test/lint/typecheck/build/compile/validator，工具合同明确时 `returncode == 0` 是合法
`exit_code` oracle。若结论只依赖该 authoritative exit code，`output_truncated=true` 可以
`pass` 并附 diagnostic warning；只有判断依赖被截断的具体输出时才重跑或保持 unverified。
文档、配置、图形、小型重命名等不因缺逐文件测试对应关系而失败；无法解释
的 actual changed file、真实非零/timeout、`no_touch` 或 repository escape 仍阻断。

Verification Runtime 对 Python 的 `.source` 执行只例外允许固定的 capability Registry source
adapter，且脚本参数只能是显式 `--check` 或 `--check --format json`。无 `--check` 的默认写模式、
隐藏 root、重复或未知参数、旧受保护 builder、其他 `.source`，以及会短路执行或关闭断言的
`-V/-O/-OO` 均在命令执行前拒绝。该规则由现有 capability source 自测持续执行只读参数矩阵，
不新增独立检查计划。

验证命令产生 snapshot、generated code、lock metadata、formatter/golden file 等合法变化时，重新
抓取 actual diff、分类新变化、纳入最终 scope 并重跑受影响验证；不要求 pre/post
`task_diff_sha256` 绝对相等。cache/coverage/build/tmp 等 volatile output 从源码审计排除。

Runner 一次流式捕获命令结果；Scope 生成 canonical `FinalScopeAudit`；Gate 只消费两者，不重新解释
同一 Diff。generated reconciliation 在 pre/post/stability observation 之间
复用纯 reclassification；稳定时收敛，持续 mutation 写 `unverified`。

public API、protocol、persistence format、security、authentication、authorization、concurrency、
resource lifecycle、state machine、data migration、broad cross-module refactor 或 release readiness
建议 fresh independent review；宿主支持真实 subagent 时使用 fresh reviewer，不支持时 self-review
+ targeted tests + risk note 仍可完成。用户是否明确要求“必须独立 reviewer 验收”的 requirement
provenance（要求来源绑定），与 reviewer/implementer identity provenance（身份来源绑定）是两层独立条件。
调用方 `independent_review_mandatory` 布尔值和 Route 生成的普通 JSON 只可作为路由或诊断输入，既不能证明
当前真实 Host 任务指令提出了该要求，也不能以 `false` 或省略证明用户没有提出。Review bundle 只接受当前本地 `HEAD` 到工作树目标，并用 audit 中的可重放输入调用 Scope
owner 实时重算；调用方缓存的 Scope status/file rows 只作诊断，repository/session/contract/task 绑定
缺失或不匹配即不具备通过资格。固定 Diff 的文件集合由经校验的 `diff --git` 文件段生成，不只依赖
`@@` 文本 hunk：rename 同时纳入 source/target，copy 只纳入 target，mode-only 与 binary 也生成文件级
evidence；mode+text 与 rename+text+mode 同时保留文本 hunk 和文件级 metadata。非法路径、裸 header
或 header/rename/copy 不一致不形成 evidence，随后与 live Scope changed files 的严格集合对账保持
inconclusive。当前仓库既没有绑定 current task instruction/requirement 的 Host
attestation，也没有原生 Host 身份证明能力；公开的同进程回执 factory 与 resolver 只绑定诊断字段，
不认证 implementer/reviewer identity，也不构成 Host identity attestation。因此 mandatory review 链
当前是 partial/unverified；即使绑定 task/session、最终 task diff、review result digest/ref、模式和时间，
也不能通过。普通序列化对象自填 `status=pass` 或 `fresh_independent` 同样只能得到 unverified。
`reviewed_at` 只接受过去 24 小时至未来 5 分钟；最终 diff 变化、跨 task/session 重用、空 diff 或身份
不可验证都会使旧复核失效。未来必须由真实 Host 绑定 instruction 摘要、requirement/policy、repository、
task 与 Scope，并由 Verification 实际消费该绑定；同时还要独立提供身份与 assignment 证明，mandatory
review 才可能通过。recommended review 在 reviewer 不可用时可降级为 self-review、targeted tests 与
residual risk，但不会冒充真实独立复核。

完成汇总分别表达执行结果与覆盖情况。required check 被 skipped、平台不可用或未运行时不得
`completion_decision=pass` 且不得 `coverage_complete=true`；optional check skipped 可保持核心结果 pass，
但必须输出 incomplete coverage 和 diagnostic warning。JSON 与 CLI summary 从同一结果结构生成，warning、
skipped、required completion 与 platform coverage 不得被摘要吞掉。
顶层 `coverage_complete` 只描述当前执行平台；其他系统列入 `not_observed_platforms`，不能据此声称三平台
已经原生实跑。子进程顶层 `coverage_complete`、`required_checks_complete`、`skipped_checks`、warnings
以及 coverage 对象由聚合器严格解析并传播；即使退出码为 0 且子状态为 PASS，只要 required coverage
不完整也必须汇总为 `unverified`，字段冲突至少汇总为 `unverified`。缺失或非布尔的 child coverage 在
无法由具体 skip 事实推导时同样保持 `unverified`。

注册的 `wuyong-verification-gate` 持有唯一 completion contract；未注册的 `internal-runtime/
verification` 与 `internal-runtime/test-evidence` 仅执行 schema、mapping 和 evidence 计算，不另建
route、review lifecycle 或第二个 PASS 判定层。
Managed admission v2 直接进入 `workflow_orchestrator.py` 与 `autonomous_loop.py`；不再经过旧
dispatcher 的 initialize/attempt/result facade。HMAC、预算、deadline、state seal、usage、
reconciliation 和 Verification 约束由这些 canonical runtime 与 Verification Gate suites 覆盖。
验证编排分 Tier-1 Smoke、Targeted、Full。单一 canonical `CheckSpec` 集合通过平台 adapter 派生
Windows/Linux/macOS 命令和条件，不维护三份完整静态列表；quick/full、顺序、命令、required 唯一性与
protected projection 摘要均由同一规范校验。Quick 不嵌套完整 Scope/Verification/Task Context，也不运行串行的 Provider 事务聚合自检（只保留静态 Registry 检查）；Full
保留全部 leaf 覆盖但去除 wrapper/aggregator 重跑。同一 suite 进程内，非 CPU resource class 使用
进程全局锁，同 class 的 Git/index/process/global filesystem 检查串行；该锁不按 repo key 细分，
也不协调外部同时启动的 suite。性能修复没有提高 outer timeout。
`source-pair-consistency-check` 在 Quick 与 Full 中只读核对全部已跟踪 `.source` 成对文件，未登记的差异直接失败。
并行检查完成为非 PASS 时，进度流立即输出既有 stdout/stderr 尾部，分别限制为 4000 字符并以
JSON 转义；安静模式及成功检查不增加该输出。检查选择、调度、继续执行及最终结果判定不变。
Architecture capability 的验证命令直接进入统一 Python 实现，由实现检测当前平台、选择兼容的
Python 3 启动器并执行核心自测；Windows/Linux/macOS 的结构计划共用同一入口和 required 语义，
未提供原生运行环境的平台保持 `not_executed`，不得由结构测试推断为已实跑。
Full 的 `workflow-runtime-selftest` 先进入 `scripts/run_workflow_runtime_selftest.py.source`，再动态加载
受保护聚合器的唯一清单。入口只把规范化后位于 `ROOT` 内、路径不含 symlink/reparse，且 exact path
已在 Git HEAD 中登记为普通 blob 的同名 `.source` 换成 canonical source；untracked、index-only、
仓库外或链接型候选均保留原受保护 `.py`。三组旧正向 fixture 由
`workflow_runtime_source_compat_adapter.py.source` 依据固定的解码摘要、类/方法集与用例数量约束精确适配，
仅把历史正向准入夹具升级为当前 Wizard 与 Policy 注册回执，不替换产品校验逻辑。
原聚合器继续决定顺序、必需项和退出码；Orchestrator 16 项、Bridge 13 项和 Host Runner 4 项均已通过，
异平台可执行路径用例作为可选未执行项结构化报告。
Windows SafeNet 路径由 `run_all_checks_protected.py` 创建仓库外字节码缓存，并把命令行（CLI）参数
固定传给 `run_all_checks_effective_protected.py`；受保护的 `run_all_checks.py` 仍是唯一执行器、状态
分类器和摘要生成器。外层启动器在读取生效启动器和运行镜像前，与
`sync_protected_healthcheck_runtime.py.source` 使用共享读取、独占写入的仓库身份锁，先确认没有待处理事务且十一个固定投影完全一致，
再以 sidecar 内固定的规范化换行后的
UTF-8 整文件 SHA-256 绑定人工维护源码并在读取前后复核，同时以抽象语法树（AST）只读解析源码内
唯一的静态投影 literal；受保护基础计划与生效计划摘要只从该 source-owned literal 取得并校验。它不导入或执行
`.source`；唯一允许补入的节点是规范
固定的 `decision-graph-selftest`，其余名称、顺序或 `CheckSpec` 差异全部失败即阻断（fail closed）。
固定物化器不维护第二份检查编排，也不接受调用方路径；Windows 只在维护者显式写模式原位更新，
写前在当前用户的仓库外固定运行目录保存 journal、backup 和 stage。受控失败只使用本次运行内存中采集的原始目标字节
回滚并校验；异常终止留下的既有事务不自动信任，当前环境旧版临时目录中的同仓库事务同样会被识别，
维护写入、正式执行与只读 `--check` 均明确阻断并要求人工处理。
POSIX 物化使用原子替换时，stage 在替换前继承目标文件 mode，避免安全创建时的 `0600` 被错误安装为
最终镜像权限；current-install 的受保护摘要读取平台中立 raw specs，Host 平台过滤只发生在实际执行计划。
外层启动器、生效启动器和独立聚合检查在执行期间都持有共享锁，维护写入必须取得独占锁。
镜像已含完全一致的
Decision Graph 检查时，补充逻辑自动不执行（no-op）。
通用 tracked-Python adapter 只读取实时 Git index blob，只在工作树读取被确认含
NUL/受保护字节或不可读时回退；普通 Python 语法错误保持原始失败，不能借 HEAD 投影变成通过。
聚合器按 Python CLI 语义定位脚本参数，兼容 `py -3`、`-B/-E/-I/-O/-OO`、`-X <value>` 与
`-c/-m`，因此解释器选项不会被误认成受保护脚本路径。
Linux、macOS 与普通 POSIX 的正式命令行直接执行人工维护的
`python3 scripts/run_all_checks.py.source ...`；Windows SafeNet 的正式命令行继续执行
`py -3 scripts/run_all_checks_protected.py ...`。POSIX 直接执行人工维护计划；Windows 生效计划通过
源码拥有的静态投影绑定到同一检查语义，内部受保护镜像 `scripts/run_all_checks.py` 不再作为独立
用户入口。`audit_skill_cluster --include-all-checks` 复用同一生效计划加载器。Decision Graph 保持
CPU 可并发检查并使用 600 秒单项超时；两条入口的全局默认均为 300 秒。完整 Provider Manager
自测的外层检查预算为 3000 秒，受保护计划的源身份与各变体摘要绑定同一预算；其他检查不变。
Manager 中断自测复用既有 180 秒等待预算，并通过进程树边界和有界收尾保留失败原因。
Check Version behavior wrapper 对完整的 20 项 Git 关系回归使用 360 秒 outer containment；真实 Windows 运行约 213 秒，内部命令 timeout、只读边界、状态聚合和失败 oracle 不变。

当前平台 Full 的完成判定只由适用的 required checks 决定，同时如实保留异平台覆盖缺口：macOS 不调度
Windows-only install-scope；Workflow Runtime、Decision Graph 与其他平台专项回归必须用结构化且精确
绑定的 optional skip 报告。`validate-skills` 缺少非原生 PowerShell runner 时报告
`required_checks_complete=true`、`coverage_complete=false`，其 warning policy 保持 diagnostic，不能把
当前平台 required PASS 重复升级为 PARTIAL。Python encoding integrity 的显式 compile artifact 只写入
解析后位于仓库外的临时根；临时根落入仓库时失败关闭，因此验证本身不再制造源码旁 `.pyc`。

受保护投影同步对事务目录核对设备、inode 和目录类型，允许目录自身正常增删条目。
文件身份继续包含链接数。目录替换、未知文件和无法核对的中断现场仍停止自动恢复。

## 地图与外部资料

六个外部 Provider 只经 Wizard 内部 Provider Hub 运行。每次请求先核对 workspace、revision、
include/exclude/no_touch、artifact root、能力、资源上限、网络/后台策略与 managed runtime 身份；runner
使用绝对路径和参数数组执行，保存有界输出、运行回执与 Candidate Bundle。Graphify、CodeGraph 和
code-review-graph 的输出都先进入候选层，不能直接修改 Code Map 或 Business Map，也不能把外部
风险分数、置信度或测试缺口提升为已验证。

内部 `provider_cli.py doctor --artifact-root <目录>` 可把真实握手回执引用的产物保留到显式提供的
空白直接目录；平台验收及恢复后的 doctor 使用该入口并核验全部产物摘要。未提供此参数的日常
诊断继续使用退出即清理的临时目录，其临时引用不能代替可下载的验收证据。

Graphify 0.9.106 的必需离线能力分成两条确定性路径：代码由公共 CLI 以 `--code-only` 提取；Markdown
和 PDF 由仓内桥接器调用固定发行包的本地提取器，并把工作区相对路径、行定位或页码写入候选输出。
需要模型参与的语义增强是可选能力，不参与标准安装、健康检查或离线提取的成功判定。

code-review-graph 2.3.9 的 build/update 通过受管解释器调用上游结构化 API；runner 检查部分解析、
后处理失败和并发争用，不能仅凭进程退出码将不完整建图登记为 success/current。CodeGraph 1.6.2
的 definitions 输出保留精确节点身份及原始关系类型；普通索引不要求存在安装测试夹具的 execute 符号。
Archify 3.2.0 握手使用原生 doctor 文本，guide 的标量置信度作为场景建议保留；运行继续关闭自动更新。

Provider 升级先按上一代自身的锁、兼容矩阵、安装回执及完整载荷验证回退快照；旧 Skill 的版本和
内容同样绑定旧安装记录。该管理核验不授予旧运行环境新的执行兼容性，普通解析仍要求当前适配器。
回退后的健康检查使用已验证的旧 Skill，并绕过未绑定的字节码缓存；替换目标碰撞检查通过后才登记提交状态。

代码业务关联按以下单向流程收口：Graphify 给出术语和关系候选，CodeGraph 确认符号与调用位置，
Code Map 记录当前实现观察，`semantic_linker` 生成跨地图候选，再由 Business Map 完成身份、冲突、
来源和时效检查并决定接纳、冲突、待复核或拒绝。`composite_projection` 只重建联合查询视图，
共享图结构继续使用既有 Graph IR；代码重命名、移动、删除或 revision 变化会传播 stale 状态。

`wuyong-code-review` 的直接调用仍进入同一 Wizard 生命周期。DELTA 先取真实 diff，再组合
code-review-graph 的结构影响、CodeGraph 的精确符号上下文、两张地图与 Architecture；FULL 分开
报告静态扫描、图提取与语义审查覆盖；TARGETED 从业务行为或故障线索反查代码、近期变化及相关
测试。Provider 结果最多形成 candidate/likely，只有真实测试或运行证据才能提升状态，整体任务仍由
既有 Verification 能力判定。

Code Map 与 Business Map 通过内部 `wuyong-graph-ir/v1` 交换稳定英文键的 Node、Edge 和增量 ChangeSet。
Python AST 提取保留相对导入点号、导入名称和目录上下文；目标仍为未解析候选，不读取导入目标。
Code adapter 保留 legacy 中文格式双向投影，Python 优先使用标准库 AST extractor，其他语言或语法错误
继续作为 regex candidate fallback。Business adapter 保留 alias、same_as、conflict 与时态区间，并把引用
到的 Code 节点投影为 namespace-safe proxy。Graph query、SQLite index 和上下文摘要都是可重建投影，
不拥有任务完成权限。共享查询按 node/edge/evidence/token 独立设界，稳定输出 shown/total、截断原因
与 `confirmed_absence|not_indexed|stale|blind_spot` 等状态；只有调用方提交已机器校验的
coverage/freshness assurance 且查询未截断时才可确认不存在。context bundle 只包含查询选中的边与证据。
普通无关 Direct 任务不查询图谱，需要 Map 事实时只消费窄切片，不加载整张图或完整 Skill 文档。

Code Map 对源码结构、route、component、dependency 和 test candidate 建立可复算图谱；Business Map
管理页面、控件、业务语义、导航、手工测试映射、采用建议与冲突。静态候选不会自动升级为已验证事实；
外部资料不可访问或内容不足时保持未验证。领域自然语言触发由 route engine 的复合谓词决定，普通只读
或非开发 Direct 任务不会加载两张地图。development write task 结束时，以 final actual diff 做 Code Map
touched-scope incremental sync，再对有实质变化的业务内容执行 Candidate→PROMOTE；缺图只做
partial/bootstrap，不触发 full BUILD。Map writer 由主任务串行持有，sync failure 使 overall status 为 partial。

Business Knowledge 是严格后继流：每个动作先从调用时 `Path.cwd()` 或显式 `--business-map-root` 解析并
验证 Business Map；无效、缺失或多候选时明确失败，且不创建输出、不启动联网。它只读 Business Map，
按复核价值组织专题，使用真实 Web/Search 补充外部领域知识，输出结构化 JSON/JSONL、业务复核材料和
可离线重建的 Knowledge Article HTML。研究只生成 Business Map adoption proposal，不直接回写 Business
Map；普通 README、单文件 bug、格式化或重构不触发该领域路由。

Knowledge Site 从同一规范化模型生成面向读者和内部自动化的独立入口。默认读者入口只显示结论、
业务解释、限制、可读资料链接和必要的时效提示；内部自动化入口使用单独索引完成质量检查。
读者页面不加载内部索引，因此没有复制两份业务事实，也不会把内部复核字段泄漏到普通读者入口。

公开命令通过 `business_knowledge_cli.py.source` 调用受保护执行实现，并在每个动作上把进程结果与
知识状态分开：兼容 `status` 保留原生命周期含义，`process_success` 只说明命令与结果合同正常执行，
`knowledge_status` 则依据目标层级、非零覆盖、全部 Topic 的 `current` 时效、所有知识缺口和未解决
冲突独立计算。返回结果同时携带 `coverage`、`freshness`、`gaps` 和 `conflicts` 摘要；渲染器与适配器
复用同一事实模型汇总函数，旧的 metrics 不能遮蔽规范化事实中的缺口或冲突。

Business Map 的 lightweight `CONTEXT.md` 是可重建语言包，只在 build/update、ontology/vocabulary 更新或
显式 refresh 时由当前已发布内容生成。PROJECT 固定按 Knowledge Page、Coverage、CONTEXT 和检查顺序
生成投影；空 Map 不创建投影，陈旧、人工追加或不支持内容会被阻断。

Business Map 生命周期统一为 `BUILD|MAINTAIN|PROMOTE|PROJECT`。Candidate Pack v2 是当前严格合同；
暂存内容通过 canonical validators 后，才以 `prepared|publishing|committed|failed` 轻量 transaction 发布。
只有 prepared/publishing 可恢复，committed 是 terminal。PROMOTE、MAINTAIN 与 PROJECT 由 KB-wide writer
lock 串行化，崩溃后按 before/after digest 与 progress 恢复。实体使用
`namespace+type+canonical_key` 稳定识别；冲突不采用 last-write-wins。Coverage 按业务对象报告完整度，
结构发布成功但内容不完整时仍明确为 partial，不得提前声明 completed。

## Context / Invocation / Prompt Governance

公开 capability 用 `user_entry/model_discoverable/internal_only` 三轴表达 invocation，
`routing.direct_activation.allowed` 单独表达是否可直接激活；版本 Registry 只表示 public/installable
inventory。生成 Registry 对 schema 1.2 只投影这四类正式事实，不用兼容 `skill.discoverable` 或派生
classification 覆盖它们。需要 `invocation.user_entry=true` 的集合直接复用
`DIRECT_ACTIVATION_ALLOWED`（由 `DISCOVERABLE_CONTRACTS` 唯一派生）；因此 Architecture 与 Workflow
Runtime 若把显式用户入口误标为 false，会在 capability 校验时被阻断。`context_governance.py` 分别计算 catalog-resident、activation、conditional 和
active-total cost；CI 只对显式 accepted baseline 做 regression，历史 milestone 独立报告。当前 accepted
baseline 为 `provider-integration-v1`；Wizard 4.24.1 的 active-total 增量为 54 bytes、约 4 token，
Workflow Runtime 增量为 0，Registry 的 context governance 状态为 `PASS`。
Context Pointer 由单一 registry owner 和 Skill compact reachability 连接；Vocabulary、
environment-cache candidate、no-op/native overlap 与 unmeasured behavior delta 由静态审计。Candidate
不自动删除，authorization/path/state invariant 受负向 fixture 保护。

## Registry、安装与生成

根 `install.bat` 选择 Windows PowerShell 后转发 `install.ps1`；`install.sh` 保留已有 macOS/Linux
分派。两个根安装入口在收到帮助参数时提前退出，不执行同步或安装。安装范围支持 `user`（默认 `~/.agents/skills`，Codex 与 Gemini/Antigravity 共用）、`codex-home`（`${CODEX_HOME:-~/.codex}/skills`）、`claude-home`（`${CLAUDE_CONFIG_DIR:-~/.claude}/skills`）、`gemini-home`（`${GEMINI_CLI_HOME:-~/.gemini}/skills`）与 `repo`。`uninstall.bat` 经
`uninstall.ps1`、`uninstall.sh` 直接调用同一 `scripts/uninstall.py`：先枚举安装根、确认路径与软件
归属，再删除已确认项目；`--dry-run` 只输出计划。`--scope all` 检查当前用户各个已知宿主技能根（`.agents`、`.codex`、`.claude`、`.gemini` 及环境变量覆盖根），
不带 `--target-root` 时，`--scope repo` 只提供使用说明；显式目标根优先于单根 scope，不能与 all 合用。卸载不跟随技能末端链接，不删除源码、其他技能或共享
运行时；活动安装和无法确认归属的对象保留并报告。卸载入口不调用故障恢复或创建恢复状态。

卸载 `.wuyong-third-party` 时，`_validate_managed` 先核实每个工具的安装回执和实际目录。
生成计划和删除前复核都按相同的目录分别计算大小，每个工具上限为 1 GiB，其余文件合计上限为 1 GiB。
整棵目录仍共用一份清单，最多 50,000 项。删除时逐项核对文件身份和摘要。

```text
provider-catalog.json + provider-lock.json + compatibility-matrix.json -> Provider installer inputs
wuyong-skill-versions.md -> 13 个 public/installable Skill installer inputs
internal-modules/registry.json -> lazy route inputs
component capability metadata -> generated registry projections
```

生成脚本只投影事实，不反向发明版本、数量或路径。标准安装严格执行：宿主检查、六个 Provider
暂存与逐个握手、Provider 原子认领、13 个公开 Skill 暂存与认领、最终交叉核对、完整回执。任一必需
Provider 失败时不会开始修改公开 Skill；Provider 认领后若 Skill 或交叉核对失败，则恢复本次事务前
的 Provider runtime、Provider bundle 与 Skill 组合。`check` 和 `dry-run` 无写入，离线安装缺少固定
artifact 时直接失败且不回退联网。Catalog/Lock 不接受 shell、任意参数或安装脚本字段。
冻结依赖目录通过 `.gitattributes` 固定为 LF 检出，Windows 与 POSIX 都以同一份原始字节核对
Lock 哈希；不通过修改哈希或放宽完整性比较接纳行尾漂移。
失败回执保持不可变且同一事务的两份内容一致；回执发布、回退或清理再次失败时，返回非零并
保留原始错误与后续错误，晚到错误写入既有 cleanup warning。legacy 回退次数取实际执行结果。
Provider 提交后验证使用的固定 root、Provider、home 与 temp 目录在取得 canonical transaction lock
前预建，并登记到既有清理身份字段。执行外部验证期间持有目录身份保护；每个 Provider 验证成功后，
只按同一份已核对清单接纳其受限输出并推进清理身份。验证失败不采纳新现场，因此已登记内容可回滚，
未知输出或身份变化仍保留并阻断清理；原命令失败和后台进程拒绝不会因回滚成功而变为通过。
公开 Skill 候选移出暂存区后，恢复清理从历史完整清单与已登记认领记录推导残余清单，继续逐项核对
暂存根、现存候选及内容身份。提交前缺失、候选内部增删替换、未知路径或认领绑定错误仍阻断并保留。
多 Skill 提交期间的备份操作保留既有 `skill-commit-started` 阶段，目录意图与认领状态照常持久化，
使部分提交、下一项备份以及移出候选后的中断仍可沿既有恢复链处理。
历史快照恢复的原子移动会消耗候选或已提升快照中的载荷。恢复入口保留不可变完整清单，
仅对已登记且已缺失的完整恢复项，从固定 active 目标核对原物理及内容身份，推导剩余清单；
现存快照项仍逐项核对。该规则贯穿恢复预检、逐项移动后的重入及最终清理，不改写历史归属，
不增加持久化字段或状态；普通快照读取保持严格，未知缺失、局部缺失或目标身份变化仍阻断并保留。
尚未发布 Provider 的失败暂存目录，在事务身份、已释放锁和未发布状态均可核对时只保留为诊断，
不作为 active 安装、不猜测删除，也不永久阻断后续新事务；身份或恢复状态不明仍保留并阻断。
阶段验证中断需要保留诊断时，在发布成对失败回执前，按既有登记清单精确移除未使用的提交后验证
空目录树。清理支持已消费空目录及删除隔离目录的重入，未知内容或物理身份变化仍保留并拒绝。
已释放锁的旧诊断只经正式恢复入口完成该清理；两个只读识别器均拒绝残留树，不进行删除或放宽
既有诊断目录合同。
`external_dependency_bootstrap.py` 只把旧命令行和 Python 调用转给 Provider Manager；CLI-Anything 由静态 legacy adapter 保持既有规则，其正式认领延迟到同一外层事务成功，失败时由同一
回退负责人恢复。该兼容链不拥有第二份 Provider 定义、锁解释或安装状态。
旧事务选择了当前已不支持的 Provider 时，恢复入口报错并原样保留现场，不回滚已有安装。
CLI-Anything 从锁定且核对为干净的 Git 提交读取既定载荷，本地核对路径和文件摘要后复制认领，
不执行上游安装脚本；计划如实报告固定 Git 获取命令与本地复制。Git 长路径设置仅作用于该次命令。
`provider_cache.py` 把固定 artifact、冻结 Python 依赖和 npm 缓存导入 SHA-256 内容地址对象库；
`cache-prepare|cache-status|cache-verify|cache-prune` 只负责导入、查看、完整核对和受控清理。缓存操作
租约（跨进程互斥凭据）串行化这些操作。仅独占新建的锁文件允许初始化；获得锁并复核文件身份后
才读写标记，现存损坏标记原样保留并拒绝，竞争锁使用有限等待。清理先核对当前/上一代状态与活动安装引用，再精确删除连续
受控换代中已证明归属、已经退休且没有活动引用的对象及其 sidecar（归属旁路记录）。双槽状态记录支持
进程意外退出后的续作。清单发布意图在全部对象核对完成后保存私有 `prepared_at`，跨秒重试复用同一
候选的完成时间，继续精确核对清单、对象、Lock 摘要及槽位身份；旧对象的验证时间保持不变。历史意图
缺少该时间但槽位已发布时仍按原合同核对；槽位尚未发布时明确保留并报告无法重建，不猜测时间或重签。
清理状态不代表缓存视图已经发布：只有最终视图不存在且尚未登记其身份的已核对私有暂存，才沿用
未发布阶段的清理路径；nonce、候选文件身份与未知内容检查保留，安装完成状态仍要求完整最终视图。
未知、被篡改、身份不符或被替换的对象阻断并保留。两个 Python Provider 的 requirements 投影由 active lock 已绑定的 `uv.lock`、
`pyproject.toml` 和固定 extras 生成，离线 drift check（漂移检查）重跑固定 `uv export` 并逐字比较，
平面缓存不能自行缩小依赖集合。标准离线
安装先核对清单与 active lock，再把对象物化到事务私有视图；该缓存只覆盖六个外部 Provider，
不包含必需的 CLI-Anything。活动安装仍引用同一锁时清理操作保护缓存，未知
文件或身份不符对象不猜测删除。
Python 源码依赖需要构建时，只使用各 Provider 锁中登记的固定构建轮文件。code-review-graph 的
watchdog 6.0.0 在 Python 3.14 上从已核对源码离线构建，使用固定 setuptools 82.0.1，不动态解析构建依赖。
Graphify、code-review-graph 和 CodeGraph 的最终物理目录由 Provider ID 与锁条目摘要生成短名称，
逻辑版本和来源身份仍由 runtime manifest 与 receipt 解释。Windows 前置检查在目标写入前用实际
归档成员或保守下界分别估算最终目录与事务暂存目录，并计入锁定 Graphify 的验证 AST 缓存及原子临时
文件路径。超过 288 字符的互操作上限即停止；该上限不是 Windows 内核最大路径，预算也不能代替
真实深路径安装证据。CodeGraph 子进程禁用非必要的 Node 编译缓存，保持验证输出的既有数量和大小上限。
受控 Python 子进程禁用字节码缓存；两个 Python Provider 的 uv 安装显式复制文件，避免与外部缓存
共享硬链接。uv 通过 `--no-cache` 使用私有 TMPDIR 内的操作期缓存，由 uv 在正常退出时回收，
避免持久 sdist 缓存链接进入严格清理清单；未知中断残留仍保持拒绝。运行时仍核对文件身份、引用关系和输出预算。
三个 Map consumer 的 copy/fallback 先验证同安装根的 Wizard Graph IR，再在 per-skill lock 下构造同根
staging；已有目标先 rename 为 backup，candidate promotion 失败时恢复旧目标，成功后才删除 backup。
遗留 lock/backup/staging 一律 fail closed，不用覆盖或清理猜测历史 outcome。
Capability 同步、校验和 Registry 构建均先由固定 `.source` adapter 加载同一个 canonical library，
再调用既有 CLI；正式验证只允许 adapter 的精确只读参数，旧受保护 CLI 不再是可接受的验证入口。
Route、内部 Module loader、Verification Runtime、Verification Gate Core、并发激活回归、Archify 配套副本安装器或 Windows 安装回归的
`.source` 变化后，维护者显式执行十二项固定映射同步，再由独立进程
`--check` 复核 Python 实际加载到的逻辑源码；Windows 根包装器、平台安装器与 Wizard 安装器在 external bootstrap、目标删除、
复制、链接和配套组件安装之前重复该只读检查，漂移时零安装写入并立即失败。安装器从不自动执行
`--write`，这条链也不扩展到受保护的健康检查运行器。
Archify 与 Graphify、code-review-graph、CodeGraph 一起由 `scripts/provider_manager.py` 安装到
`.wuyong-third-party`；Archify 继续使用旧兼容位置或 runtime manifest 明确指向的受管位置。仓库
快照仅在网络迁移、离线缓存与回退完整验证完成前保留，不是第二个公开 Skill。被删除 alias 只在集中
legacy normalization 数据中转换，不加载旧目录或增加生命周期。
Windows 目录替换仅对删除共享类错误执行短时有界重试，每次重试重新校验源目录身份和目标缺失；
已核对的只读受管文件按同一文件句柄删除，不修改只读属性；身份或内容不匹配时保持原状，符号链接
不会因清理而修改其目标。发布前后的目录与清单内容均
绑定到同一份已校验数据；恢复位置被其他对象占用时保留备份并明确报告恢复未完成，不覆盖占用者。
`.github/workflows/provider-platform-e2e.yml` 在 `main` 推送或手动触发时安排 Windows、Ubuntu、macOS
的根安装、真实 Provider 端到端检查、交叉核对与幂等重装。`provider_recovery_e2e.py` 在真实安装后
执行发布前失败、提交后交叉验证失败与历史快照发布中断，再从正式入口恢复并运行安装目录中的
六 Provider 身份检查、代码查询和 Archify 校验。它复用正式根入口而不新增安装状态机；
`provider_side_effect_probe.py` 在安装前后独立比较系统 Python/npm 包、进程与持久 PATH、Agent 配置、
shell profile 和 Git Hook 摘要，不依赖安装回执自己的声明。Windows 进程查询使用编码后的 PowerShell
命令，避免并发探针互相匹配；真实 Provider 进程匹配规则保持不变。比较报告保留 baseline 摘要和
当前独立快照，供成功判定复算。`provider_acceptance.py` 将实际源码 tree、平台、运行身份与必需报告
绑定，逐项拒绝未执行、SKIP、缺失检查、越界/间接路径和内容摘要不符；失败诊断上传独立于成功核验。
三平台结论必须来自对应真实宿主或托管运行记录，远端 CI 仍须核对实际 SHA、run、job 与产物。
根 Skill 的 `skill.capability.json` 直接承载 hybrid manual/generated 投影；已删除无人同步的 Workflow
capability `.source` sidecar，避免第二个手工事实源。

## 失败语义

- 范围/权限不足：执行前 `block|needs_user_decision`。
- CAS、lease、identity、symlink/reparse 或绑定冲突：fail closed，旧状态保留。
- unknown outcome：先 reconcile process/result/artifact identity，不能盲目重试。
- 默认宿主预算耗尽：`replan_required` 并暂停重规划；`user_explicit/budget_exhausted` 尚无真实 Host 适配路径。
- 验证不完整：`partial|blocked|unverified|waived_by_user`，不能宣称 pass。
- commit/push/publish 只按当前用户授权；本仓维护落在 `main`；force push 与 PR 创建分别要求当前用户明确授权。

Verification/Scope 与 Git 发布是两个生命周期。Verification 在工程实现阶段形成完成判定；用户当前
message 明确要求 commit、push 或 commit 后 push 时，Router 只提出对应动作请求，不信任 caller
boolean、task intent、引用文本或只读/否定表述；Host 以同进程 `AuthorizationContext` 绑定该消息，
canonical Policy allow 后也不把发布动作重新包装为 Verification Gate，
也不补跑 Scope close、review、test、lint、build、format 或 codegen。发布直接使用原生 `git add`、
`git commit`、`git push`，并只报告 Git 的真实结果。动作级授权不扩张到新分支、force push、PR 或凭据
处理；`scripts/safe_commit.py` 只是可选的显式文件辅助脚本，不是 Wizard 的发布边界。

## 更新触发器

执行链、状态机、数据流、授权边界、持久化、恢复、并发、失败语义、Verification 或发布规则
发生变化时，同一提交更新本文件和 `CHANGELOG.md`。

## 简明技术中文与上游同步

显式调用或中文技术说明、操作步骤、接口文档的撰写／改写归一化为
`route_modifier=simplified-technical-chinese`，沿用 Wizard 生命周期，并与自然表达修订保护配合。
明确拒绝优先；普通解释聊天、纯代码、营销／法律原文和非中文目标不自动触发。
独立只读 checker 接受文件或 stdin，保留调用 cwd，使用固定上游词表，不联网、不改文稿。
默认命中仍返回 0；`--strict` 仅在“必须”级命中时返回 1。检查不能证明事实正确，也不构成诊断门禁。
升级以目录锁串行化同仓库同步，核验旧快照与 vendor 未被修改，再导出指定提交并事务替换。
首次同步在发布前重核目标仍缺失，拒绝覆盖期间出现的文件。失败尝试恢复旧文件；
恢复失败时保留备份并报告具体位置，不能以清理临时目录丢失唯一旧副本。运行检查不触发升级。

## Diagram Design 默认安装与读取

根安装器 `--install-skills` 的 ensure/check/plan 与独立 Wizard 安装均接入固定资源包。
安装按固定 ZIP 摘要及逐文件摘要核对，原子认领独立资源目录；已有损坏目录拒绝覆盖。
资源安装成功后若 Provider 事务失败，资源保留供重试，不属于 Provider 历史回滚。
离线使用缓存根下 `diagram-design-<commit>.zip`；plan/check 不联网写入，显式跳过外部依赖时跳过。
明确绘图意图后默认校验完整包内代码与资源，由 design_operations 执行所选程序；不运行上游安装、自更新或品牌问询。
卸载核对完整身份，未知或历史内容原样保留。


## 外部 Skill 完整执行与升级检查

文稿执行为完整源程序装载→宿主模型逐阶段实际执行→原程序检测／报告→阶段类型、输入与程序摘要、可改范围重定位、字面保护及最终输出链校验。准备程序不能返回完成，缺少后端失败。多 profile 逐次使用前一真实输出，冻结区间在每次编辑后重定位。

Image 必须实际调用后端并接收真实图像，标准 API 使用同进程 canonical Policy，拒绝 caller bool 和任意凭据目标。图形设计初始选择后端；失败不切换。CLI-Anything 开发产物实际运行测试，开发通过不产生生产审计或发布权限。

外部升级命令只读官方 API，比较固定提交与完整运行／许可变化；缺少身份、截断 diff 或网络失败不能判为无需整合。代码和安装 pin 保持不变，采用新版本需显式同步与行为验收。


## 音视频

给视频配音同时选中 wuyong-vedio 和 wuyong-voice。一句话生视频选中视频能力。外部仓库按需独立安装。
media.py 的 render 按项目入口调用引擎，核对视频流、时长和解码；指定旁白时还要核对音轨。
analyze 校验上游探针摘要，抽帧和生成镜头时间表后由宿主结合原片补全内容分析。
voice.py 只用回环地址上的 VoiceStudio，支持 `--auto-serve` 临时离线启停与音色核对；align-takes 与转写前核对实际本地引擎，缺少词时码时不补造。
autopilot 支持 `--reuse-from` 按任务与视觉摘要增量复用已核验的旁白 WAV 和画布镜头（全命中零浏览器启动），支持 `external_clip` 静音混排已授权外部视频片段、提取 `cover.png`，并由 canvas_renderer 按 16:9 横屏或 9:16 竖屏原生排版逐帧渲染。workbench 导出 CSP 锁死的离线 `storyboard.html` 与 8 维外部补镜 `prompts.json`。可选场景字段 direction 只影响分镜和提示单。review 列出重点试拍、同主体镜头与复听线索，实际画面和声音需在出片后核对。
import-foley 记录授权和核听声明并转为 48 kHz WAV。autopilot 按镜头首帧加偏移放置拟音，越界停止，按实测人声区间压低音量。render-3d 仅在指定 camera_shake 时校验和采样外部 CC0 数据。外部源码通过 media.py --repo 按需准备。
compose 默认产出无字幕纯净母带 `film_clean.mp4` 与带字幕成片 `film.mp4`（支持 `soft_dip` 镜内柔和黑场与 bgm 第三音轨头尾淡化及人声窗平滑闪避）。reburn-captions 核对母带与时间轴摘要后仅重编码画面（`-c:a copy` 保持 AAC 数据包一致）完成单/双语或预设字幕重烧。
search-assets 返回候选。fetch-assets 重新查询并核验许可、网络目标和媒体解码。
显式 TUN 选项只放行允许域名的 198.18.0.0/15 地址。适用服务商条款的下载需显式确认并保留标记。
polyhaven-fetch 校验资源并生成 CC0 署名台账。render-3d 校验场景、隔离启动受信脚本、逐帧验收，
记录实际引擎与降级原因，封装为 stock_video。Blender 缺失时仅相关命令报告 unavailable。
register-image 检查宿主回执、授权声明和实际文件。两条登记路径均写入新素材清单和署名文件。
media.py validate 校验素材和分镜，voice.py batch 按 jobs 逐句合成 WAV、回传 takes。
plan 按实测时长安排画面，或锁定原片显示时间戳检查旁白窗口，超长返回 needs_rewrite。
init --timeline 重算新片时间轴并按帧生成多镜头工程。逐词高亮须有与旁白匹配的转写，否则按句显示。
compose 从输入重算时间轴，混剪图片、实拍片段和数据卡，混合原声与旁白、生成 SRT，缺少烧录条件时报告 partial。
verify 复算并检查解码时间、末句信号、峰值和字幕，生成首中尾抽帧。听感和画面仍需复核。
