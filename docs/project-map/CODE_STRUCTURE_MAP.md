# 代码结构地图

## 外部来源与同步入口

现役外部来源由整合来源 Registry、六项 Provider Lock 和三项 no-vendor 参考共同覆盖。
Archify 完整快照固定至 `7e45f36c`，根目录与运行包保留 Apache-2.0 原文；同步器核对已审查的
MIT 或 Apache-2.0 声明、许可证文本与完整 Git blob，其他许可仍要求复核。
Diagram Design 2.6.153 的 298 个运行资源进入非发现包；适配器增加 PlantUML 原始文本导入。
CLI-Anything 内置运行资源采用后续完整提交；外置 Codex Skill 保持正式发布 v0.4.0 的固定身份，
两条采用关系分别核对资源摘要及现有安装回执。各公开 Skill 的完整来源映射仍由生成的整合 Registry 投影。


## Moli 运行边界

Moli 1.1.23 是第六个必需 Provider，来源和六平台发行身份由 `external-projects/provider-{catalog,lock}.json`
及兼容矩阵持有。`provider_manager.py` 安装完整发行资源；Provider Hub 核对原生运行身份。
`internal-runtime/browser/moli_browser.py` 复用现有目录句柄和进程隔离能力，提供 fetch 与 CDP 入口；
`references/browser.md` 持有浏览器使用与回退合同。不新增公开 Skill 或内部 Module。

本地图只投影当前稳定拓扑。精确名称、版本、route 和文件清单分别以公开版本 Registry、
内部 Module Registry、capability metadata、源码和测试为准。

## 执行与领域主链

```mermaid
flowchart TD
    U[用户 / Agent] --> W[wuyong-task-wizard]
    U -. 只读恢复别名 .-> R[wuyong-task-resume]
    R --> W
    W --> SS[internal-runtime/session-store]
    SS --> D[Native Direct Execution]
    P -. 当前 user message 的动作级授权 allow .-> G[Native Git commit / push]
    SS --> M[Optional Managed Workflow]
    D --> S[internal-runtime/scope-lock]
    D -. 按 task/assignment 只读裁剪 .-> MC[internal-runtime/agent-context]
    MC --> GIR[internal-runtime/graph-ir]
    MC --> CM
    MC --> BM
    MC --> BK
    D -. 相关代码检索 .-> LS[internal-runtime/local-search]
    LS --> PH
    LS --> X[xerj 短生命周期本地检索]
    D --> V[Verification Gate]
    M --> WR[wuyong-workflow-runtime]
    WR --> TC[Task Context]
    WR --> AP[Artifact Provenance]
    WR --> PKG[unregistered internal-runtime packages]
    W --> P[Policy Enforcer]
    W --> CM[wuyong-code-map]
    W --> ARCH[wuyong-architecture]
    BM --> ARCH
    CM --> ARCH
    W --> BM[wuyong-business-map]
    BM --> BK[wuyong-business-knowledge]
    W -. 明确绘图意图 .-> IREG[internal-modules/registry.json]
    IREG --> DD[Diagram Designer]
    DD --> RUN[新图默认入口 run_bundled_archify.py]
    RUN --> PH[internal-runtime/provider-hub]
    PH --> AR[核对 managed Archify 身份与回执]
    AR --> AC[Archify 公开命令行接口]
    DD -. 既有输入辅助 .-> DO[DiagramSpec（图形规格）校验与按稳定 ID 修改]
    DO -. 明确兼容需求 .-> LR[旧本地渲染工具]
    W --> TI[Task Init]
    W --> SM[Skill Maintenance]
```

图从上到下阅读。明确绘图意图命中后，`run_bundled_archify.py` 是新图默认绘制与交付入口；
它默认经 Provider Hub 读取同安装根的 runtime manifest 并核对 Archify 身份，只有 managed candidate
完全不存在时才允许经过核对的开发覆盖。DiagramSpec 分支只处理既有输入的校验、修改或明确兼容需求，不是默认后端。
Archify 固定运行来源不会因此成为公开 Skill。

## 注册与投影关系

```mermaid
flowchart TD
    subgraph PUBLIC[公开版本投影]
        direction TB
        PUB[wuyong-skill-versions.md]
        PUB --> W[wuyong-task-wizard]
        PUB --> R[wuyong-task-resume]
        PUB --> CM[wuyong-code-map]
        PUB --> ARCH[wuyong-architecture]
        PUB --> BM[wuyong-business-map]
        PUB --> BK[wuyong-business-knowledge]
        PUB --> CR[wuyong-code-review]
        PUB --> STC[wuyong-simplified-technical-chinese]
        PUB --> LAT[wuyong-less-ai-tone]
        PUB --> IMG[wuyong-image]
        PUB --> VID[wuyong-vedio]
        PUB --> VOICE[wuyong-voice]
        PUB --> WR[wuyong-workflow-runtime]
    end

    subgraph INTERNAL[内部模块注册关系]
        direction TB
        IREG[internal-modules/registry.json]
        IREG --> TC[Task Context]
        IREG --> AP[Artifact Provenance]
        IREG --> P[Policy Enforcer]
    end

    subgraph PROJECTION[能力元数据投影]
        direction TB
        CAP[component capability metadata]
        CAP --> GEN[generated registry projections]
    end
```

三组关系各自从上到下阅读：公开版本表投影 13 个公开 Skill，内部模块注册表登记按需能力，组件能力
元数据生成聚合 Registry。投影不改变各组件在执行主链中的调用方向。

## 顶层区域

| 区域 | 当前职责 | 权威性 |
| --- | --- | --- |
| `README.md`、`AGENTS.md`、`CLAUDE.md`、`GEMINI.md` | AI 导航、多宿主共享规范（`AGENTS.md` 为唯一共享规则事实源）以及 Claude Opus / Gemini 宿主入口绑定 | 现行规范 |
| 根级 `wuyong-*/` | 13 个同时支持 Codex、Claude Opus（Claude Code）与 Gemini（Gemini CLI / Antigravity）的 public/installable Skill 源码；Architecture 内含 8 个非公开条件加载 operation reference | Skill 实现源；模型可发现性另由 capability 元数据表达 |
| `wuyong-task-wizard/` | 六职责入口、多宿主调用归一化（`$wuyong-*`、`/wuyong-*`、`@wuyong-*`）和内部能力宿主 | Wizard 合同源 |
| `wuyong-task-wizard/internal-modules/` | 7 个按窄 route lazy-load 的内部 Module | Module 实现源 |
| `wuyong-task-wizard/internal-runtime/` | Provider Hub、Project Intelligence、Session Store、Scope drift、Agent Map Context、Graph IR、Decision Graph、test evidence、foundation、execution adapter、verification 等确定性 package | 非公开运行库；Provider Hub 只解析和调用固定 Provider，Project Intelligence 是可重建联合投影，均不拥有第二套任务生命周期 |
| `scripts/` | Registry/metadata 生成、Context/Invocation/Prompt governance、统一 Provider/Skill 安装、内容寻址离线缓存、静态 legacy adapter、独立全局副作用探针（覆盖 Codex、Claude 与 Gemini 宿主配置）、验证编排、Direct activation 的纯内存 telemetry/A-B 分析，以及 no-touch CodexMgr 所需的 compatibility script | `provider_manager.py` 拥有唯一安装事务；`external_dependency_bootstrap.py` 只转发旧调用，`provider_cache.py` 只管理数据，不执行清单内容；`provider_side_effect_probe.py` 只在安装前后采集摘要并比较，不写 Provider 状态 |
| `test/`、`selftests/` | 合同、fixture、平台和端到端回归 | 测试事实源 |
| `registry/`、`schemas/` | capability schema、Context Cost baseline、Context Pointer、Vocabulary 与生成投影 | authored governance + 派生索引；版本仍归版本 Registry |
| `install.*`、`platform/` | 先事务安装并核对 6 个必需 Provider，全部成功后再从 Registry 安装 13 个公开 Skill；支持 `user`（默认 `~/.agents/skills`，Codex 与 Gemini/Antigravity 共享）、`codex-home`（`${CODEX_HOME:-~/.codex}/skills`）、`claude-home`（`${CLAUDE_CONFIG_DIR:-~/.claude}/skills`）、`gemini-home`（`${GEMINI_CLI_HOME:-~/.gemini}/skills`）与 `repo` 范围 | `scripts/provider_manager.py` 是统一实现；跨核对失败恢复旧组合，支持 check、dry-run、doctor、内容寻址离线缓存与 Windows 路径预算；`install.bat` 转发 `install.ps1`，POSIX 保留 `install.sh`，帮助参数在安装前退出 |
| `uninstall.*`、`scripts/uninstall.py` | 卸载指定安装根或 `all`（枚举 `.agents`、`.codex`、`.claude`、`.gemini` 等已知多宿主技能根）中的 `wuyong-*` 技能及归属明确的配套软件 | Shell 与 Windows 入口共用 Python 卸载实现；支持无写入预览，技能链接只删除链接，保留共享工具及无法确认归属的对象 |
| `.github/workflows/provider-platform-e2e.yml` | `main` 推送或手动触发时，在 Windows、Ubuntu、macOS 安排根安装、六 Provider 能力、真实恢复、幂等重装和独立副作用比较 | `provider_recovery_e2e.py` 调用正式故障/中断与恢复入口；`provider_acceptance.py` 核验源码身份和必需产物，拒绝 SKIP、缺失及摘要错误；工作流存在不代表三平台已经通过 |
| `docs/project-map/` | 当前结构、逻辑、业务投影及变更账本 | 人工同步视图 |
| `codex_context/`、`codex_artifact/` | 每次 Wizard 激活的最近三组 Session Store archive；admitted Managed Workflow 另存 canonical context/state/artifact | 运行产物，不是源码事实源；两种 namespace 的权限与清理合同分离 |
| `3rd-project/` | 旧 Archify 兼容快照与 simplified-technical-chinese 固定完整源码快照 | Archify 运行仍优先 managed Provider；STC checker/规则从固定快照同步到独立 Skill 的非发现 vendor 目录 |
| `external-projects/`、`upstream-audits/` | 保存 Provider Catalog、active Lock、兼容矩阵、冻结依赖、fixtures、采用规则与历史记录 | 外部来源与版本事实；Catalog/Lock 是数据，不能注册任意执行命令 |

`prompt-packs/` 与无调用方的 `templates/agent-friendly-project/` 已删除。普通任务不再通过
prompt pack、profile、通用项目脚手架或角色模板加载方法论。旧 `templates/shared-memory/`
HOT/WARM/COLD 上下文池也已删除；Task Context 不维护第二套 context index 或自动加载生命周期。

## Public/installable Skills（13）

| Skill | 版本 | 结构角色 |
| --- | --- | --- |
| `wuyong-task-wizard` | 4.43.0 | 唯一公开任务生命周期入口，references/evidence-checks.md 提供按需证据核对；支持 Codex/Claude Opus/Gemini 多宿主调用归一化、Provider Hub、审查路由、自然表达与简明技术中文检查、每任务 10 MiB 节点进度自动保存、最近三组 session archive、Git/filesystem 双模式 Scope、Policy/Verification 收口与非 trivial 默认 helper 协作 |
| `wuyong-architecture` | 0.2.1 | 目标架构意图、Architecture Map、8 个按需 operation reference、统一 Python 验证实现与平台适配入口 |
| `wuyong-task-resume` | 0.6.1 | user-only project-local canonical snapshot 只读恢复别名（跨宿主共享工程目录状态） |
| `wuyong-code-map` | 1.8.2 | 可复算代码图谱、Provider 候选接纳、前端源码拓扑、统一 Graph IR adapter、有界查询与 Honest Zero |
| `wuyong-business-map` | 1.5.1 | 业务事实与代码业务正式关联的唯一接纳负责人；保留 Candidate v2、terminal transaction、BUILD/MAINTAIN/PROMOTE/PROJECT 与 freshness 投影 |
| `wuyong-business-knowledge` | 1.3.2 | 只读消费 Business Map；同一模型投影 Reader 与 Reviewer/Agent 双视图，并分离进程成功与知识完整度 |
| `wuyong-code-review` | 0.1.1 | 经 Wizard 归一化的 DELTA、FULL、TARGETED 审查运行、覆盖率、发现项与验证状态合同 |
| `wuyong-simplified-technical-chinese` | 0.1.1 | 独立简明技术中文规范、词表与只读检查；完整上游快照可同步升级 |
| `wuyong-less-ai-tone` | 0.5.1 | 中英文改写、逐条标注、全文审读与前后检测报告；完整合入四个固定上游编辑技能，保留各自许可证与来源摘要，支持独立安装 |
| `wuyong-vedio` | 0.6.0 | media_sources.py 与 source_providers.py 检索素材，asset_registry.py 核验回执。autopilot.py、canvas_renderer.py 与 shot_cache.py 支持一句话生片、9:16 竖屏重排、单镜增量缓存与外部视频混排，workbench.py 导出离线分镜工作台和镜头复核清单，camera_shake.py 采样手持轨迹，foley.py 登记本地拟音，sfx_synth.py 与 bgm.py 负责音效与背景铺底闪避，captions.py、compose.py 与 qc.py 负责双母带输出、零重混音字幕重烧、响度与拼图验收，project.py 生成 Web 工程，analyze.py 抽帧分析 |
| `wuyong-voice` | 0.3.1 | VoiceStudio 本地服务（支持 `--auto-serve` 自动启停与音色预检），batch.py 逐句合成测时，align.py 与 transcribe.py 输出带词级时间戳的转写 |
| `wuyong-image` | 0.2.0 | 通过真实宿主（Codex `image_gen__imagegen`、Gemini `image-generator`、Claude 宿主图像后端）或已授权后端生成和编辑图片，校验实际图像文件、尺寸与透明度 |
| `wuyong-workflow-runtime` | 3.7.4 | 仅经可信 Wizard/Policy 注册与完整 binding 准入后的 Managed 持久化、恢复、并发和默认宿主预算；通用 Session Store 不触发准入 |

Invocation 三轴由 capability metadata 管理；public/installable 不等同于 model discoverable。版本事实源是 `wuyong-skill-versions.md`，其次是各 Skill 的 `VERSION`。

## Registered Internal Modules（7）

| Module | 当前边界 |
| --- | --- |
| `wuyong-diagram-designer` | 0.10.1；默认安装 Diagram Design 设计资源；新图默认经 Provider Hub 解析 Archify 后绘制和交付；DiagramSpec 校验、修改及旧渲染器仅作内部检查或明确兼容工具 |
| `wuyong-policy-enforcer` | 0.13；普通本地可逆动作默认 allow，高风险 route 待正式 Policy 三态决策后才可执行 |
| `wuyong-verification-gate` | 1.3；real command/oracle、mode-bound local final workspace diff、live Scope mapping 与绑定最终 diff 的独立复核 |
| `wuyong-task-context` | 0.22.2；project-local Managed snapshot、CAS、lease、resume 与平台安全存储（含 macOS Seatbelt 沙箱 `O_SEARCH` 祖先遍历）；通用 session archive 不是恢复源 |
| `wuyong-task-init` | 0.5.1；用户显式项目 initialize/refresh/validate |
| `wuyong-artifact-provenance` | 0.1.1；Managed canonical roots、安全相对路径、anchored read、运行产物清单与知识修订建议；不把通用 session manifest 冒充 provenance |
| `wuyong-skill-maintenance` | Registry/capability/version 与外置 Git relation |

精确路由与依赖以 `wuyong-task-wizard/internal-modules/registry.json` 为准。Wizard 安装包内的
确定性路由引擎只在肯定的绘图意图命中后按需加载 `wuyong-diagram-designer`；普通直接执行加载
0 个内部模块。新图默认由 `run_bundled_archify.py` 绘制与交付：它经 Provider Hub 从同安装根的
`provider-runtime.json` 解析固定 Archify；旧 `.wuyong-third-party/archify` 在一个兼容周期内继续
由相同 resolver 做完整性校验，只有 managed candidate 完全不存在时才允许显式开发覆盖，再以参数数组调用公开命令行
接口（CLI）。DiagramSpec 校验器、修改器和旧本地渲染器只保留为内部检查或明确兼容工具；它们
不能在 Archify 已经开始执行后掩盖失败，也不拥有业务事实或任务完成权限。Mouse Skill 不导入、
修改或复刻 Archify 内部实现；Archify 3.2.0 的 SVG/PNG 等格式只由交互查看器导出，本轮不声明
不存在的无界面导出命令。纯代码库、数据结构定义、校验器与运行位置解析器不额外注册为内部模块；
已经退役的启动桥接、旧适配器和门面合同不因固定快照而恢复。

## Unregistered Deterministic Packages

```text
wuyong-task-wizard/internal-runtime/
  provider-hub/
  local-search/
  project-intelligence/
  session-store/
  scope-lock/
  agent-context/
  graph-ir/
  decision-graph/
  test-evidence/
  foundation/
  execution-adapter/
  verification/
```

`provider-hub/` 是未注册的内部运行库：Catalog、Lock 和兼容矩阵只提供描述与固定身份，四个
provider-specific adapter 构造参数数组；resolver 只接受 managed runtime 或经过身份核对的显式开发覆盖。
Provider 原始输出先转成 Candidate Bundle，不能直接写入 Code Map、Business Map 或最终审查发现项。

`local-search/` 按 `local_search_plan` 调用受管 xerj。Provider Hub 核对运行身份。检索包只复制选定源码，并限制文件数、字节数和运行时间。查询完成后关闭本地服务，删除临时索引。位置与片段保持候选性质，不修改两张 Map，不替代 Verification。

`project-intelligence/` 只重建 Code Map、Business Map 与 Architecture 的联合查询投影。代码业务
关联由 Code Map 提供实现观察，Business Map 负责正式接纳；共享图结构继续只使用既有 Graph IR。

`wuyong-less-ai-tone/` 独立持有自然表达能力：`scripts/naturalness_rules.py` 保存从 mouse-writer
提炼的表达模式与 Markdown 保护，`scripts/natural_prose.py` 提供只读 `check`／`compare`，条件合同
位于该技能的 `references/natural-prose.md`。由根 Registry 安装，无原工程路径、外部模型或持久状态依赖，
不拥有完成权限，也不注册为内部 Module。

该技能的 `scripts/vendor/lieflat-less-ai-tone/` 只保存固定提交的检测源码、语义判据和许可证，
`upstream.lock.json` 记录来源和摘要。原创适配器 `scripts/lieflat_check.py` 提供有界单篇诊断与候选，
`scripts/update_less_ai_tone_snapshot.py` 同步及核验固定依赖；上游 Skill 不进入公开发现或安装清单。

`guides.lock.json` 固定 shuorenhua、humanizer 与 Humanizer-zh 的审阅版本、来源摘要和 MIT 许可证位置；
`scripts/guide_sources.py verify` 只核对本地记录与许可。`references/editorial-boundaries.md` 和
`references/english-prose.md` 保存原创采用说明，`scripts/english_prose.py` 为现有检查器提供有界英文候选。
不携带这三个项目的上游 Skill、插件、安装器或模型评测运行器，不增加公开入口或内部 Module。

`session-store/` 是每次 Wizard 激活都会调用的未注册 package：在工作目录下创建相同 `session_id`
的 Context/Artifact pair，使用跨进程锁、原子控制文件、不可变 marker、基础 secret scan 与可恢复
prune intent；按 `created_at+session_id` 只保留最新 3 组。它只删除自身 namespace 中 marker 完整
匹配的 session，未知/损坏目录原样保留；归档故障只停用本任务 Store，不阻断已授权工程执行。
不分配 task id，不提供 Resume/CAS workflow state，
也不删除 Managed Workflow canonical state。

`agent-context/` 是 Direct Execution 可用的只读、stdout-only Map 切片 package：按当前
task/assignment 和 token budget 从既有 Code Map、Business Map `CONTEXT.md`、Business Knowledge
Review Pack 选择相关事实，报告 revision/digest、freshness、coverage、shown/total、truncation 与
gaps。canonical source CLI 由摘要绑定的窄 adapter 加载受保护实现，只替换 Code Map 多信号累计排序；读取、
安全边界、预算和输出仍由原实现持有。它不创建 task id、Map、`codex_context` 或 `codex_artifact`，
不启动 BUILD/refresh/research，也不进入 Internal Module Registry。

`graph-ir/` 是 Code Map 与 Business Map 共用、并由 Business Knowledge 直接复用的未注册内部 library：
`unified_graph_ir.py` 是唯一实现，`unified-graph-ir-v1.schema.json` 固定机器合同。两个 Map 的
domain adapter 通过 path-anchored loader 消费它；该目录不是 public Skill、Module 或 route，也没有
手工维护的 deployed mirror。GraphChangeSet 支持稳定的跨 revision identity 和增量观察记录，并要求
删除 node 时同时声明相关 edge 删除。查询合同分别限制 node/edge/evidence/token，稳定报告
shown/total、截断原因与 Honest Zero；context bundle 不得回填查询未选择的边或 raw evidence。

`decision-graph/` 是 Graph IR 的 task-domain adapter（任务领域适配器）：`decision_graph.py` 拥有不可变工程 Decision
记录、固定关系语义、完整性校验、双向因果查询、先例候选、影响分析和可重建投影，但不注册为
Skill 或 Module。节点只保存各 canonical owner 的规范引用；Action 与 Outcome 在 v1 不建立独立
节点，前者没有现成稳定 `action_id`，后者仍由 WorkUnit result 与 Verification 结果拥有；先例结果只
聚合计划选择、规范引用与原样验证结果。`managed_integration.py` 是 Wizard/host 的 post-commit
组合 adapter：canonical owner 先提交并释放锁，它再派生 workflow/run 作用域身份、验证引用闭包并
批量写图；Runtime 不反向导入它。字段级合同、
CLI、经过实际渲染检查的架构图和边界说明见
[`internal-runtime/decision-graph/README.md`](../../wuyong-task-wizard/internal-runtime/decision-graph/README.md)。

Business Map 的知识强化继续位于 `wuyong-business-map/` 内部确定性实现：Candidate Pack v2 是当前
admission 合同，v1 仅用于历史读取或确定性归一化。Pack 先形成暂存快照，依次检查业务定义、关系、
身份、缺口、冲突、页面与生命周期，再由 `admission/transactions/<pack-id>/transaction.json` 记录
owned file set、before/after digest 与 publish progress 并发布 canonical state。`committed` 是不可重放写入的终态，
staging 可清理；`admission/.writer-lock` 以本机进程证据保护 PROMOTE/MAINTAIN/PROJECT 写入。该目录不是 Workflow Runtime、
public Skill、Internal Module、数据库或第二知识库；最终 Knowledge Page、Coverage 与 CONTEXT 都是从
committed canonical snapshot 重建的 projection。公开 Skill 为 13 个，Registered Internal Module 为
7 个。

`foundation/` 1.4 是原 Runtime Foundation 确定性代码的内部 package，不再是可路由 Module。
`scope-lock/{scope_guard.py,git_scope.py}` 是 Scope 的 canonical owner；`foundation/assets/runtime/`
中的同名文件是逐字部署镜像，由 `scripts/sync_scope_guard_runtime.py --check` 校验 SHA parity。
它记录任务开始时的真实 workspace baseline：Git worktree 使用 HEAD/branch/status evidence，普通目录
使用递归 content/mode/symlink/directory evidence；最终从同模式 actual diff 检查 workspace boundary、
`no_touch` 和 unrelated change，不提供 path/expansion/Dirty waiver 的写前审批 API。
Scope hot path 以 request-local `WorkspaceObservation` 批量采集 Git 或 filesystem 事实；后续分类和
Verification reclassification 复用同一 observation。current v5 Session 使用无 legacy migration 的 fast load，
active write 只查询 repository identity 对应的 live index。profile hook 默认关闭，仅测试时记录
Git subprocess、filesystem walk、扫描、SHA 和阶段耗时。
`execution-adapter/` 只保留白名单、无 shell 拼接、timeout、截断标记、artifact 捕获、process
identity、unknown outcome 与 redaction。它们不得出现在用户菜单或 ordinary direct route。
当前 execution adapter 版本为 0.2；它只接受与 task、请求、能力、目标范围和当前 Policy 决策绑定的
同进程可信授权对象，序列化输入不能自行升级为执行权限。
`scripts/habit_agent_cleanup_gate.py` 不注册、不路由，只导出 no-touch CodexMgr 已证明消费的
`STATUS_VALUES` 四值 persisted completion-safety vocabulary；旧 Habit evaluator、CLI、Skill
与 dedicated selftest 不随之恢复。

根 Skill capability 的唯一 canonical 文件是 `skill.capability.json`；同步器在该文件上维护
hybrid manual/generated 投影。无生成器、无生产消费者的 Workflow `skill.capability.json.source`
sidecar 已删除，相关测试只读取 canonical JSON。SafeNet 所需的脚本 `.source` 不受此规则影响。
`scripts/source_pair_consistency.py` 只读核对全部已跟踪 `.source` 与其同名文件的逻辑字节一致；有意不同的
成对文件登记在 `registry/source-pair-exemptions.json`，固定同步工具只覆盖其中一部分。
`skill_capability_lib.py.source` 是当前 capability 生成与校验语义的明文事实源；Registry 构建、
capability 同步和 capability 校验分别通过三个固定 `.source` adapter，在导入既有受保护 CLI 外壳前
加载该事实源，不复制构建、同步或校验逻辑。Verification Runtime 仅接受这三个 adapter 的精确只读
参数，并拒绝旧 CLI。`validate_skills_shell_adapter.py.source` 只为 Windows 确定性发现本机 Git Bash 并把
UTF-8 环境传给既有 validator，不把该结果表述为 Linux/macOS 原生实跑。
`sync_wizard_routing_runtime.py.source` 只物化 Route 引擎的根级/安装包运行副本、Session Store、Wizard
自测、安装包内 Module loader、Verification Runtime、Verification Gate Core、并发激活回归、Archify 配套副本安装器及其两份入口回归和对应 Windows 安装回归；十二个映射固定且不接受调用方路径。
Windows 根包装器、平台安装器与 Wizard 安装器只在任何安装写入前执行
`--check`，维护者才可显式执行 `--write`。该同步器不处理 `run_all_checks.py`。
`scripts/run_all_checks.py.source` 是人工维护的编排事实源，`scripts/run_all_checks.py` 是 SafeNet
受保护的内部可执行镜像。`sync_protected_healthcheck_runtime.py.source` 只拥有外层启动器、runner、v3 sidecar、
生效启动器、六份回归与聚合检查的十一个固定投影；Windows 原位写入保持目标文件身份和属性，journal、backup 和 stage
均保存在当前用户的仓库外固定运行目录。受控失败只使用当前进程内存中采集的原始目标字节回滚；异常中断留下的既有事务
不自动恢复，当前环境旧版临时目录中的同仓库事务也会被识别；维护写入、只读检查与正式执行都会阻断并要求人工处理。外层启动器、生效启动器和独立聚合检查
复用共享读取、独占写入的仓库身份锁，启动检查前还要求十一个投影完全一致。
Linux、macOS 与普通 POSIX 的正式
入口是 `python3 scripts/run_all_checks.py.source ...`；Windows SafeNet 的正式入口是
`py -3 scripts/run_all_checks_protected.py ...`。Windows 命令行（CLI）通过固定启动器
`run_all_checks_effective_protected.py` 加载镜像，`protected_healthcheck_plan.py` 以 sidecar 内固定的
规范化换行后的 UTF-8 整文件 SHA-256 绑定权威源码并在读取前后复核，同时以抽象语法树（AST）
只读解析源码内唯一的静态投影 literal；受保护基础计划和生效计划摘要只从该 source-owned literal
取得并校验，必要时
补入唯一的
`decision-graph-selftest`。正式执行不导入或执行 `run_all_checks.py.source`；固定物化器只在维护者显式写模式
逐一同步十一个固定映射，并复核逻辑字节与目标身份；镜像
已经包含规范完全一致的 DG 检查时不再补入（no-op），原 `run_all_checks.py` 仍独占受保护路径的
执行和结果摘要，但不是独立用户入口。
`scripts/healthcheck_canonical_entry.py` 与 `run_healthcheck_canonical_entry_selftest.py` 只验证固定的
入口文档、CI、行为测试和兼容调用声明，不保存 quick/full 检查列表；
`audit_skill_cluster --include-all-checks` 复用 `run_all_checks_effective_protected.py` 的加载器。
Workflow Runtime 的 canonical runner 是 `workflow_orchestrator.py`，bounded state machine 是
`autonomous_loop.py`；旧 `autonomous_dispatcher.py` 第二 CLI 无生产调用方且不在 capability 的
supported command/required-file 合同中，已与其 stale test 一并移除。
`autonomous_workflow_bridge.py` 只接受同一进程注册的 canonical Wizard workflow decision 与 Policy
`AuthorizationContext`；注册绑定原始 decision/intent/contract 对象及摘要，消费后才物化默认宿主预算、
签发 runtime authority 并建立包含范围、执行、验证、完成条件、证据和预算的完整 admission binding。
普通 JSON/CLI 只能分类，不能注册执行权限。Runtime API 支持 `host_safety_default/pause_replan`，但当前没有真实
Host adapter 调用可信注册，也没有把用户显式预算绑定为 `user_explicit/hard_stop`；正式 Host 执行链仍不可达。
`scripts/run_workflow_runtime_selftest.py.source` 是 Full 中 Workflow Runtime 聚合的 source-owned 入口：
它动态加载受保护聚合器持有的唯一测试清单，仅使用路径受限且 Git HEAD 已登记的同名 `.source`。
无 source 的三组旧正向 fixture 经 `workflow_runtime_source_compat_adapter.py.source` 的固定摘要、抽象语法树结构与
用例数量约束后，仅升级已知的可信准入夹具，不替换产品验证逻辑。原聚合器仍负责顺序、必需项和退出码；
Orchestrator 16 项、Bridge 13 项和 Host Runner 4 项已通过，当前平台不适用的可执行路径用例作为可选未执行项报告。
`verification/` 与 `test-evidence/` 是 `wuyong-verification-gate` 调用的确定性执行 package，
不注册、不独立路由，也不形成第二个 completion authority。旧 command guard facade 已删除，
命令、Git 与 publish 风险统一由 `wuyong-policy-enforcer` 的 canonical engine 判定。
Verification Gate 的 canonical core 只有一份；`verification_gate_runtime.py` 是 path-anchored thin
loader，不再维护第三份 661 LOC 逻辑镜像。`run_all_checks` 把 check 组织为 leaf DAG，并用
`cpu|git_repo|scope_repository_index|process_registry|browser|filesystem_global` resource class 表达
真实冲突；同一 suite 进程内，每个非 CPU class 使用进程全局锁，同 class 全部串行，CPU 可共享。
外部并行 suite 不受该锁协调。Quick 只跑 Tier-1 smoke，完整 Runtime fixture 留在 Full。新增 performance/complexity
guards 约束稳定操作次数和退役架构回归；wall clock 只作诊断。
`wuyong-architecture/selftests/platform_validation_selftest.py.source` 是统一 Python 验证实现，
capability 的机器命令直接调用该入口；入口检测当前平台并选择兼容的 Python 3 启动器，Windows 优先
使用 `py -3` 读取 SafeNet 保护文件。POSIX shell 与 Windows PowerShell 脚本只保留为调试适配入口。
平台投影测试只证明命令派生，不把当前 Windows 主机冒充为原生 Linux/macOS 实跑。

## 依赖方向

```text
用户目标
  -> Wizard
    -> every activation: Wizard Session Store -> newest 3 bounded context/artifact pairs
    -> Direct: workspace baseline -> native execution -> final scope drift audit -> Verification Gate
    -> Managed: trusted Wizard decision + registered Policy object -> full binding -> Workflow Runtime
       -> Task Context / Artifact Provenance / internal runtime packages
    -> explicit/high-risk: Policy / Init / Maintenance
    -> 明确绘图意图: Diagram Designer -> run_bundled_archify.py（新图默认）
                                      -> Provider Hub -> 经核对的 managed Archify -> 公开命令行接口
                                      -> DiagramSpec 校验/修改（既有输入辅助）
                                         -> 旧本地渲染工具（仅明确兼容需求）
    -> domain intent: Code Map / Business Map / Business Knowledge / Code Review

Business Map -> deterministic lightweight `projections/CONTEXT.md` language pack
Business Map -> Business Knowledge（只读依赖）
             -> canonical `.source` CLI adapter -> protected execution core
             -> 业务复核材料 / static HTML projection

wuyong-skill-versions.md -> 13 个 public/installable Skill / VERSION -> provider_manager Skill transaction
external-projects Provider Catalog + Lock + Compatibility Matrix -> provider_manager Provider transaction
flat offline cache -> provider_cache content-addressed objects/manifest -> provider_manager transaction-private cache view
external_dependency_bootstrap facade -> provider_manager -> static legacy adapter -> same Provider/Skill transaction
3rd-project/archify + archify.upstream.json -> 迁移期离线/兼容校验来源（不计入 public Skill）
internal-modules/registry.json -> lazy internal modules
component capability -> generated registry projection
source + contracts -> tests/selftests -> verification
```

不可倒置：生成 Registry 不覆盖版本事实源；internal Module 不成为公开入口；snapshot、worker
result、cache、地图和运行 artifact 不拥有完成权限；运行产物不成为源码或长期知识的默认事实源；
本地图形产物或 Archify 绘图检查结果都不取得 mouse-skill task completion authority。

## Runtime 与平台结构

每次 Wizard 激活的 bounded session archive：

```text
<WORKING_DIRECTORY>/codex_context/wizard-sessions/<session_id>/current-context.md
<WORKING_DIRECTORY>/codex_context/wizard-sessions/<session_id>/state.json
<WORKING_DIRECTORY>/codex_artifact/wizard-sessions/<session_id>/manifest.json
<WORKING_DIRECTORY>/codex_artifact/wizard-sessions/<session_id>/files/
```

两侧相同 immutable marker 证明 pair 归属；成功 `start` 后仅保留最新 3 组。Context 只放 bounded
operational summary 与 artifact links，不保存 secret、raw payload 或私有思维链。这个 archive
不进入 Resume candidate，也没有任务完成权限。

Managed Workflow 的唯一 current snapshot：

```text
<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

canonical workflow state：

```text
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json.update.lock
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/verification-results/<receipt_sha256>.json
```

Workflow Runtime 持有 workflow state、更新锁与收据链接；Verification Gate 持有结果收据的字段合同、摘要和验收结论；Managed Decision Graph adapter 安全写入固定收据路径，并通过 Runtime 的修订号 CAS 附加链接。

按需 Decision Graph 记录与投影：

```text
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/decision-graph/decision-records.json
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/decision-graph/graph-index.json
```

`decision-records.json` 是追加式不可变记录集合；`graph-index.json` 固定
`non_authoritative=true`，删除或损坏后可从记录完全重建。canonical record mutation 只在 active workflow
lease、workflow revision CAS 与 store digest CAS 都成立时写入；store update 还必须保持身份、revision
严格增加、`updated_at` 单调不回退和旧记录完整超集。非权威投影也可在 inactive workflow 上由显式
`rebuild` 持 workflow state lock、重读最新 store 后安全恢复。两者作为 artifact links 绑定回 canonical workflow state。

Session Store 使用 project-local 目录/reparse 检查、跨进程文件锁、同目录 atomic replace 与
prune-intent 恢复，并对其 artifact 施加每文件/总量上限和基础 secret scan。Managed POSIX adapter
使用 anchored descriptors/flock/inode revalidation；Windows adapter 使用
verified-parent handles、reparse rejection、named mutex 与 handle-based replace。控制文件由
Task Context 的 `secure_control_file.py` 安全读写；新增的有根目录约束原子写接口复用同一
Windows handle/POSIX `dir_fd` 机制。原始运行材料只进入 `codex_artifact`，Markdown context 只保存
摘要、manifest、handoff 与 links。运行产物管理从同一 anchored read 绑定 path、size、object、
ancestor identity 与 SHA-256。真实 bytes 的 secret 扫描不能被调用方自报 redaction 绕过；仓库当前
没有受限材料平台 adapter，因此该级别固定 fail closed。

## 更新触发器

以下变化必须同步本文件：目录或组件增删移动、公开/内部发现边界变化、Registry/安装/生成
依赖变化、runtime package 所有权变化、平台存储路径变化、测试层或事实源变化。

## 简明技术中文

`wuyong-simplified-technical-chinese/` 是独立可安装 Skill；本地 `scripts/check.py` 调用
`vendor/tools/check.py`，并按上游相对布局携带规范、词表、测试样例与两份许可证。
`scripts/update_stc_snapshot.py` 从指定本地 Git 提交更新完整快照及运行子集，
`3rd-project/simplified-technical-chinese.upstream.json` 绑定提交、树、版本、路径、模式和内容摘要。
上游完整工程保留原始 `SKILL.md`，该入口不进入 vendor、公开安装或路由。代码使用 MIT，规范与词表使用 CC BY 4.0。

## Diagram Design 外部资源

`diagram_design_resources.py` 与 `templates/diagram-design-lock.json` 由内部 Diagram Designer 持有。
Provider Manager 的默认 Skill 安装编排先安装资源，再执行原六 Provider/Skill 事务；资源独立原子安装。
资源位于技能根 `.wuyong-diagram-design/<commit>/`，包含原样 LICENSE 与完整 skills/diagram-design 子树。
上游源码不进入本仓或公开 Skill Registry。模块通过校验入口获得 reference 路径，Archify 负责默认渲染。


## 外部 Skill 代码合成与图像入口

公开可安装 Skill 为 13 个，包含根级 `wuyong-image`。`registry/external-skill-integrations.json` 绑定现役 8 来源及所属代码，`scripts/build_external_skill_integrations.py` 生成投影，`external_skill_integrations.py` 核验／只读检查升级。

Less AI Tone 的 `prose_pipeline.py` 调用 `zh_operations.py`、`en_operations.py`、`lieflat_operations.py`，完整固定资源在 `scripts/vendor/`。Image 的 `image_runtime.py` 连接真实 Host／已授权 API 并验证图片文件。Wizard 内合入 CLI-Anything runtime；Diagram Designer 合入完整 Diagram Design bundle 和 `design_operations.py`。STC 继续直接运行固定上游代码。


## 可选音视频仓库

视频技能内的 blender_plugin.py 负责外置进程、帧验收和封装，blender_templates/ 持有固定脚本，
blender_scene.schema.json 定义场景字段。polyhaven.py 复用 media_sources.py 的 HTTPS 通道，
model_guard.py 校验独立 glTF 和 Radiance HDR 文件。Blender 不属于必装运行环境。

`external-projects/media.lock.json` 固定四个默认仓库和十一个可选工具的 Git 提交，`external-projects/locks/media` 锁定视频依赖。
`external-projects/media.py` 将外部项目放入用户级 MOUSE_MEDIA_HOME，与技能发现目录分开。
语音环境由 voice.py 和上游 uv.lock 单独管理。
