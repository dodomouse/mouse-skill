# Wuyong Skill 能力集

本文说明当前公开能力、内部运行组件及其职责边界。精确字段由公开版本注册表、内部组件注册表、能力元数据、源码和测试维护，本文不展开内部审查编号或过程映射。外部能力提供方（Provider）是由内部适配器（负责核对身份、构造受控参数并归一化输出的代码）调用的运行组件，不是公开 Skill，也不拥有 Wuyong 的代码或业务事实。

## Design boundary

```text
Native GPT-5.6 Sol / Claude Opus / Gemini+ engineering
        │
        ▼
Wizard: instruction / risk / authorization / admission / verification / report
        │
        ├─ every activation ─ bounded Session Store ─ newest 3 marked context/artifact pairs
        │
        ├─ Direct Execution ─ native single/temporary agents + Git/Verification ─ no Managed state
        │
        └─ admitted Managed Workflow ─ Context / Runtime / Artifact / Decision Graph
```

集群统一支持 `Codex`（`$wuyong-*`）、`Claude Opus / Claude Code`（`/wuyong-*`）与 `Gemini CLI / Antigravity`（`/wuyong-*`、`@wuyong-*` 或渐进式 Skill 发现），模型基线为 `[gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]`。共享执行规则由 `AGENTS.md` 唯一权威维护，`CLAUDE.md` 与 `GEMINI.md` 仅承载对应宿主绑定；安装范围支持 `--scope user|codex-home|claude-home|gemini-home|repo`（`user` `~/.agents/skills` 由 Codex 与 Antigravity/Gemini 共享，`claude-home` 为 `${CLAUDE_CONFIG_DIR:-~/.claude}/skills`，`gemini-home` 为 `${GEMINI_CLI_HOME:-~/.gemini}/skills`），`codex_context` 与 `codex_artifact` 保持为宿主中立的稳定工程本地运行目录名。

Skill 不再教授普通任务理解、计划、切片、接口设计、测试整理、环境诊断、普通 Review、并发判断或总结，也不把普通本地可逆操作包装成授权事件。当前任务直接授权必要的项目内读写、测试、构建、代码生成、支持文件和 task-owned process 生命周期；保留面只包括用户硬约束、真实 workspace/no-touch/secret/外部风险边界、可复现验收、项目持久化、跨会话恢复、宿主 adapter、可复算地图和运行产物完整性。

Direct Execution 的并行目标是安全前提下缩短 wall-clock：每次激活中的非 trivial 任务在 initial scope 后默认至少请求 1 个宿主原生 helper（纯串行实现用只读影响面/验证 helper），Skill 指令即宿主所需授权；trivial 任务或用户明确要求单 Agent 时保持单 Agent，更多 helper 由独立调查、独立验证、mandatory independent review、多个无共享写冲突 work unit 或用户明确要求多 Agent 触发。只有 Host 已观察到的 requested helper 才成为 consumer-edge wait target。分离写路径可并行，精确 resource-conflict writer ID 或共享写冲突只冻结相关 writer；宿主 unavailable 时普通任务显式回退单 Agent。整个 task tree 同时最多 5 个 agents（Main 计入，helpers/workers 合计最多 4 个），Direct、Managed、verification 与 nested spawn 共用 Host live-count slot。该能力不建立 task id、Managed Context/Artifact 或第二套 scheduler；通用 Session Store 只保存 bounded summary/manifest。Wizard 最终用户报告前 finish 当前 session，再采样 Host-local clock，并以带 UTC offset 的系统时间作为最后一行。

方案讨论保持独立判断：用户判断与假设需要核验，不默认视为事实。Agent 以事实、可复现实证、约束和权衡检验前提，指出反例、隐含成本与更优替代方案；禁止谄媚、拍马屁、迎合式同意和无依据赞美，但不为反对而反对。除非目标有歧义、不安全或未授权，不得借挑战前提改写用户目标。

明确绘图意图命中时，Wizard 才按需加载 `wuyong-diagram-designer`（内部图形设计组件）。当前
Wizard 4.27.2 与 Diagram Designer 0.8.0 通过 Provider Hub（内部 Provider 解析和执行库）核对
Archify 3.1.0 的受管安装，再调用其公开命令行接口。DiagramSpec（图形规格）校验和旧兼容入口
不会形成并列绘制路径，也不能在 Archify 已经开始执行后接管失败。固定快照及上游 `SKILL.md`
不注册为公开 Skill；普通任务和否定绘图请求不解析或启动 Archify，任何图形检查结果也不能自动
升级为整个任务完成。

## Public discovery

<!-- BEGIN GENERATED: public-capabilities -->
<!-- SOURCE OF TRUTH: wuyong-skill-versions.md + skill.capability.json. DO NOT EDIT. -->

| Component | Invocation |
| --- | --- |
| `wuyong-task-wizard` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-task-resume` | `USER_ENTRY` |
| `wuyong-code-map` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-architecture` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-business-map` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-business-knowledge` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-code-review` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-simplified-technical-chinese` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-less-ai-tone` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-image` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-vedio` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-voice` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-workflow-runtime` | `USER_ENTRY+MODEL_DISCOVERABLE` |

Only `model_discoverable=true` descriptions pay catalog context cost; user-only entries remain installed and explicitly callable.
<!-- END GENERATED: public-capabilities -->

## Registered internal capabilities

<!-- BEGIN GENERATED: internal-capabilities -->
<!-- SOURCE OF TRUTH: wuyong-task-wizard/internal-modules/registry.json + module.capability.json. DO NOT EDIT. -->

| Capability | Invocation | Role |
| --- | --- | --- |
| `wuyong-diagram-designer` | `INTERNAL_ONLY` | `communication-artifact` |
| `wuyong-policy-enforcer` | `INTERNAL_ONLY` | `internal-support` |
| `wuyong-verification-gate` | `INTERNAL_ONLY` | `internal-support` |
| `wuyong-task-context` | `INTERNAL_ONLY` | `execution-mode` |
| `wuyong-task-init` | `INTERNAL_ONLY` | `project-initialization` |
| `wuyong-artifact-provenance` | `INTERNAL_ONLY` | `internal-support` |
| `wuyong-skill-maintenance` | `INTERNAL_ONLY` | `audit` |

普通 Direct Execution 不按任务类别加载 Module；内部能力只由命中 branch 的 Wizard lazy-load。
<!-- END GENERATED: internal-capabilities -->

## Unregistered deterministic packages

```text
wuyong-task-wizard/internal-runtime/
  scope-lock/
  agent-context/
  graph-ir/
  provider-hub/
  project-intelligence/
  decision-graph/
  test-evidence/
  verification/
  foundation/
  execution-adapter/
```

它们是脚本、schema（结构约束）和宿主适配器，不是供用户选择的 Skill 或内部能力入口。
`provider-hub/` 只负责固定 Provider 的解析、选择、受控执行、健康状态和运行回执；
`project-intelligence/` 只生成可重建的代码业务联合投影。两者都不拥有任务、确认、恢复、验证或
最终报告，也不进入公开技能注册表。

`agent-context/` 只在任务需要地图事实时，从已有 Code Map、Business Map 与 Business Knowledge 生成
有界只读切片，不建立或刷新地图，也不持久化。`decision-graph/` 只在已准入的 Managed Workflow
确有工程决策记录时使用；普通工程澄清仍直接使用当前对话，不恢复第二套持久生命周期。

## 外部 Provider 分工

Provider Hub 依据受管运行清单选择每项能力的主要 Provider，必要时只增加一个结构交叉检查工具，
不会无条件运行三套完整代码索引。

| Provider | 主要职责 | 不拥有的职责 |
| --- | --- | --- |
| Graphify | 必需离线路径确定性提取代码、Markdown、PDF 候选及来源位置；Office 依赖随环境安装，Office 处理需另行授权并经 `document-extraction` 调用；模型语义增强仅在另有后端和授权时可用 | 不替代 Code Map，不直接写 Business Map，不把推断关系或图聚类结果当成已确认事实；模型语义增强不是标准安装成功条件 |
| CodeGraph | 精确查询符号、源位置、调用者、被调用者和影响链，为定向缺陷分析及代码业务关联补充实现位置 | 不决定业务规则，不接管 Code Map，不自动配置 Agent、共享 daemon（常驻后台进程）或全局命令 |
| code-review-graph | 作为差异审查的主要结构影响工具，生成受影响流程、最小审查上下文和测试缺口候选 | 不把风险分数或测试缺口直接升级为最终审查发现，不拥有验证结论 |
| Archify | 接收可信投影，校验和交付 `architecture`、`workflow`、`sequence`、`dataflow`、`lifecycle` 及 Before / Delta / After 架构差异图 | 不推断缺陷、变更安全性或真实影响，不接管 Diagram Designer 或 Wizard |

Provider 原始输出必须先绑定本次运行回执，再由适配器归一化为候选包。Provider 节点标识、置信度、
风险分数和图聚类结果不能直接成为 Wuyong 稳定身份、业务边界或验证结论。Provider 缺失时可以继续
使用内建 Code Map 和模型原生代码阅读能力，但必须明确报告缺失能力和降级覆盖范围；普通任务不
联网安装或升级 Provider。

## `wuyong-code-review`

`wuyong-code-review` 是第 8 个公开 Skill。用户可以直接调用它，但调用会归一化到现有
`wuyong-task-wizard` 生命周期，并复用同一组任务范围、运行记录、验证与最终报告，不创建第二套
审查会话或完成判定。

| 模式 | 输入与处理重点 | 必须如实报告 |
| --- | --- | --- |
| `DELTA` | 两个提交或引用、当前工作区相对基线的真实差异；code-review-graph 提供结构影响候选，CodeGraph 补充精确符号上下文 | 实际差异、影响覆盖、测试或运行验证、未覆盖区域和剩余风险 |
| `FULL` | 全仓结构检查，并按入口、公共接口、持久化、并发、资源生命周期、安全敏感路径、关键业务流程和测试等高风险分区进行语义审查 | 静态扫描、图提取、语义审查、支持或不支持语言、排除路径、截断结果、已审查与未审查分区；建成全仓图不等于逐行审查完成 |
| `TARGETED` | 从模块、业务功能、故障描述或缺陷线索出发，经 Business Map、代码业务关联、Code Map、CodeGraph、近期变化和相关测试收敛范围 | 找到的实现链、仍需运行证据的条件、误报条件和新鲜度 |

外部 Provider 的结果最多形成 `candidate` 或 `likely` 状态；只有可复现测试或运行结果才能继续提升。
整个任务是否完成仍由既有 Verification（验证能力）根据真实命令和退出状态判定。

## 代码与业务联合投影

```text
Code Map（代码节点和当前实现） ──┐
                                ├──> 联合查询投影（可重建、只读）
Business Map（业务事实和正式关联）┘
                 │
                 └──> Architecture（当前边界、目标边界和依赖意图）
```

联合查询投影不是第三套事实源。Code Map 只保存业务关联的反向查询投影，不复制业务事实；Business
Map 继续决定代码业务关系是采用、替换、冲突、需要复核还是拒绝。代码重命名、移动、删除或修订变化
会把关联标记为过期或需要复核，必须重新解析身份，不能仅凭同名自动迁移旧关系。

## Provider 与 Skill 安装事务

```text
宿主检查
  -> 暂存四个固定 Provider
  -> 核对来源、版本、完整性和运行身份
  -> doctor（健康诊断）/ smoke（最小功能试运行）/ adapter handshake（适配器握手）
  -> 原子认领受管 Provider 组合
  -> 暂存、核对并更新 10 个公开 Skills
  -> 最终交叉核对
  -> 写入安装回执
```

任一必需 Provider 在下载、离线缓存读取、核对、安装或握手时失败，公开 Skills 都保持不变。Provider
已经认领而后续 Skill 安装或最终交叉核对失败时，安装器恢复本次安装前的 Provider、运行清单和
Skills，不留下新旧版本混合组合。普通任务不会触发这条安装或升级事务。

`scripts/external_dependency_bootstrap.py` 仅保留旧调用方式并转发给 Provider Manager；CLI-Anything 的固定行为由静态 legacy adapter 实现，认领、回退和回执仍归同一次安装事务，不形成第二套安装流程。离线缓存由 `provider_cache.py` 按 SHA-256 内容地址管理，`cache-prepare`、`cache-status`、`cache-verify`、`cache-prune` 分别完成导入、查看、完整核对和受控清理，均不直接安装 Provider。该缓存只覆盖四个代码智能 Provider，不包含必需的 CLI-Anything；全新隔离用户目录需先联网安装并核对 CLI-Anything。Python requirements 由 active lock 已绑定的冻结文件生成并离线逐字对账，缓存不能自报依赖集合；缓存操作租约（跨进程互斥凭据）串行化换代、物化和清理。只有连续受控换代中已证明归属、已经退休且没有活动引用的对象会被删除，活动对象、未知对象和身份不符对象保持不动，双槽状态记录支持进程意外退出后的精确续作。

Graphify、code-review-graph 和 CodeGraph 使用由激活锁条目摘要派生的短物理目录名，完整运行身份保存在清单和回执中；Archify 继续使用兼容受管位置。Windows 深路径实装回执的安装期预算最长为 286 字符，提交后的受管树实测最长为 266 字符；任何目标写入前会同时核算最终目录与事务目录，超过 288 字符的互操作上限时明确阻断。仓库的三平台 GitHub Actions 工作流只提供远端执行入口，并在安装前后用独立只读探针对比全局包、PATH、配置、Git Hook 和 Provider 相关残留进程；在托管运行器实际完成前不构成 Windows、Ubuntu 或 macOS 已通过的结论。

Archify 的旧 `.wuyong-third-party/archify` 位置至少保留一个兼容周期：只有目录、清单、版本和入口
身份全部一致时才能解析；半安装或身份不符时报告不可用，不允许改用命令搜索路径中的另一个
Archify。`run_bundled_archify.py` 已通过 Provider Hub 解析受管理安装与旧路径；
`install_archify_companion.py` 仅保留旧调用方所需的只读兼容核对入口：它要求四个 Provider 属于
同一次受管安装，不再单独下载、复制或安装 Archify，也不参与标准根安装或保存 Provider 状态。

## Architecture Intelligence

根级 `wuyong-architecture` 是一个公开 Skill，而不是八个平级入口。它按意图加载 domain-analysis、bounded-context-design、module-design、dependency-analysis、architecture-review、architecture-document、adr-management 与 refactoring-planning reference。

```text
Business Map（业务事实） + Code Map（当前实现事实）
        -> Architecture（目标边界 / 允许依赖 / current-target delta / ADR）
        -> Refactoring Plan（迁移意图）
        -> Wizard 执行；必要时才准入 Workflow Runtime
        -> Verification Gate 最终验收
```

Architecture Map 是带修订、生命周期与检查状态的可校验快照，不替代上述事实；技术分层不能自动成为业务边界，公共模块也必须有稳定语义、契约与负责人。

## 职责归属

| 事项 | 负责组件 |
| --- | --- |
| Wizard 六项职责 | `wuyong-task-wizard/SKILL.md` |
| 公开版本 | `wuyong-skill-versions.md` 中的 JSON 注册表 |
| 内部按需路由 | `wuyong-task-wizard/internal-modules/registry.json` |
| 实际改动范围 | `internal-runtime/scope-lock/README.md` 及结构约束和脚本 |
| Agent Map Context | `internal-runtime/agent-context/`；只读任务投影 |
| 操作政策 | `wuyong-policy-enforcer` 及 `policy_engine.py` |
| 最终验证 | `wuyong-verification-gate` 及运行时测试结果 |
| 工作流持久化 | `wuyong-workflow-runtime` 合同 |
| 工程决策记录和因果投影 | `internal-runtime/decision-graph`；其他对象仍由各自负责人维护 |
| 快照与恢复 | `wuyong-task-context` 合同和平台适配器 |
| 运行产物完整性 | `wuyong-artifact-provenance` schemas/scripts |
| 代码和业务知识 | Code Map 与 Business Map 的结构约束和校验器 |
| 目标架构意图 | 根级 `wuyong-architecture` 的 Architecture Map 合同和校验器 |

自动生成的能力注册表只是当前投影。历史架构进入发布说明或项目地图变更记录，不参与当前路由。

## Platform state

POSIX 和 Windows secure snapshot 都受支持。POSIX 使用 anchored `dir_fd`；Windows 使用 verified-parent handles、reparse rejection、named mutex 和 handle-based replace。Resume、Wizard、capability metadata 和 tests 必须从同一实现事实投影；不允许保留“Windows 总是 unsupported”的旧叙事。

Resume 省略 task id 时按 active lease、workflow/run identity、branch/worktree 与 latest valid
incomplete 的 deterministic dominance 自动选择；正常 workspace drift 自动 reconciliation。
Managed Workflow 只有在 canonical Wizard 决策与 Policy 授权对象完成同进程可信注册，并提供覆盖
身份、路径、命令、验收、验证、证据和预算的完整 execution binding 后才准入；准入后授权正常
project-local snapshot/context/artifact 写入，不逐次要求用户确认。Runtime 使用自身 UTC 时钟物化默认
`host_safety_default/pause_replan/replan_required` 预算，恢复复用随状态签名保存的原预算封套，不重新
采信调用方 JSON。当前尚无把真实用户显式预算转换为 `user_explicit/hard_stop/budget_exhausted` 的
Host adapter；secure path、CAS、lease 与并发 ownership 仍是确定性边界。

## Removed lifecycle layers

- 退役的公开 modifier、facade 和独立别名目录；
- 固定角色、固定并发编组、worker prompt/bus 和历史 planning lifecycle；
- 普通认知方法论、重复检查层和重复知识处理层；
- 已并入 Code Map 或 Business Map 的独立摄取与前端映射 Module。

兼容只存在于一个 telemetry-free legacy normalization JSON，不恢复目录、安装项、状态机或 artifact。
