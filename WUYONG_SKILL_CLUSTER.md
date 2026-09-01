# Wuyong Skill Cluster

当前架构投影。机器事实以公开版本 Registry、内部 Module Registry、capability metadata、源码和测试为准；本文件不复制字段级合同。

## Design boundary

```text
Native GPT-5.6 Sol+ engineering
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

Skill 不再教授普通任务理解、计划、切片、接口设计、测试整理、环境诊断、普通 Review、并发判断或总结，也不把普通本地可逆操作包装成授权事件。当前任务直接授权必要的项目内读写、测试、构建、代码生成、支持文件和 task-owned process 生命周期；保留面只包括用户硬约束、真实 workspace/no-touch/secret/外部风险边界、可复现验收、项目持久化、跨会话恢复、宿主 adapter、可复算地图和运行产物完整性。

Direct Execution 的并行目标是安全前提下缩短 wall-clock：存在独立调查、独立验证、mandatory independent review、多个无共享写冲突 work unit，或用户明确要求多 Agent 时才请求 helper；trivial 与纯串行任务保持单 Agent。只有 Host 已观察到的 requested helper 才成为 consumer-edge wait target。分离写路径可并行，精确 resource-conflict writer ID 或共享写冲突只冻结相关 writer；宿主 unavailable 时普通任务显式回退单 Agent。整个 task tree 同时最多 5 个 agents（Main 计入，helpers/workers 合计最多 4 个），Direct、Managed、verification 与 nested spawn 共用 Host live-count slot。该能力不建立 task id、Managed Context/Artifact 或第二套 scheduler；通用 Session Store 只保存 bounded summary/manifest。Wizard 最终用户报告前 finish 当前 session，再采样 Host-local clock，并以带 UTC offset 的系统时间作为最后一行。

方案讨论保持独立判断：用户判断与假设需要核验，不默认视为事实。Agent 以事实、可复现实证、约束和权衡检验前提，指出反例、隐含成本与更优替代方案；禁止谄媚、拍马屁、迎合式同意和无依据赞美，但不为反对而反对。除非目标有歧义、不安全或未授权，不得借挑战前提改写用户目标。

明确绘图意图（diagram intent）命中时，Wizard 才按需加载现有 `wuyong-diagram-designer`。当前
Wizard 4.23.0 与 Diagram Designer 0.6 将 `run_bundled_archify.py` 设为新图默认绘制与交付入口；
该入口使用显式可执行文件或根目录配置，或通过内部运行位置解析器校验 Archify 2.15.0 固定快照和
随 Wizard 安装的隐藏配套副本，再调用 Archify 的公开命令行接口。DiagramSpec（图形规格）校验、按稳定标识（ID）
修改及旧本地渲染器文件只保留为内部检查或明确兼容工具，不是并列绘制路径，也不能在 Archify
已经开始执行后接管失败。固定快照及上游 `SKILL.md` 不注册为公开 Skill；普通任务和否定绘图请求
不解析或启动 Archify，任何图形检查结果也不能自动升级为整个任务完成。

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
| `wuyong-workflow-runtime` | `USER_ENTRY+MODEL_DISCOVERABLE` |

Only `model_discoverable=true` descriptions pay catalog context cost; user-only entries remain installed and explicitly callable.
<!-- END GENERATED: public-capabilities -->

## Registered internal capabilities

<!-- BEGIN GENERATED: internal-capabilities -->
<!-- SOURCE OF TRUTH: wuyong-task-wizard/internal-modules/registry.json + module.capability.json. DO NOT EDIT. -->

| Capability | Invocation | Role |
| --- | --- | --- |
| `wuyong-chrome-access` | `INTERNAL_ONLY` | `execution-support` |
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
  decision-graph/
  test-evidence/
  verification/
  foundation/
  execution-adapter/
```

它们是脚本、schema 和 host adapter，不是供用户选择的认知 Module。`agent-context/` 只在 task/assignment
需要 Map 事实时，从已有 Code Map、Business Map 与 Business Knowledge 投影生成预算受控的只读 stdout
切片，不 BUILD/refresh/research、不持久化。`decision-graph/` 只在 admitted Managed Workflow 存在实质工程
Decision，或明确读取既有 precedent/impact/trace 时按需加载；canonical owner 提交后由 Wizard/host 组合
adapter 记录不可变 Decision 与关系，并从这些记录重建非权威投影。无实质 Decision 时不创建图文件；
普通工程澄清仍直接使用当前对话，不恢复已退役的 Decision Session、cryptographic-style receipt 或第二套持久生命周期。

## Architecture Intelligence

根级 `wuyong-architecture` 是一个公开 Skill，而不是八个平级入口。它按意图加载 domain-analysis、bounded-context-design、module-design、dependency-analysis、architecture-review、architecture-document、adr-management 与 refactoring-planning reference。

```text
Business Map（业务事实） + Code Map（当前实现事实）
        -> Architecture（目标边界 / 允许依赖 / current-target delta / ADR）
        -> Refactoring Plan（迁移意图）
        -> Wizard 执行；必要时才准入 Workflow Runtime
        -> Verification Gate 最终验收
```

Architecture Map 是带 revision、lifecycle 与 evidence status 的可校验快照，不替代上述事实源；技术分层不能自动成为业务边界，公共模块也必须有稳定语义、契约与 owner。

## Canonical ownership

| Concern | Single source |
| --- | --- |
| Wizard six responsibilities | `wuyong-task-wizard/SKILL.md` |
| Public versions | `wuyong-skill-versions.md` fenced JSON |
| Internal lazy routes | `wuyong-task-wizard/internal-modules/registry.json` |
| Scope | `internal-runtime/scope-lock/README.md` + schema/scripts |
| Agent Map Context | `internal-runtime/agent-context/` schema/runtime；只读 task-scoped projection |
| Policy | `wuyong-policy-enforcer` schema + `policy_engine.py` |
| Verification | `wuyong-verification-gate` + canonical runtime/test-evidence |
| Workflow persistence | `wuyong-workflow-runtime` contracts |
| Engineering Decision records and causal projection | `internal-runtime/decision-graph` schema/runtime + post-commit managed adapter；其他对象仍归各自 owner |
| Snapshot/resume | `wuyong-task-context` contracts and platform adapters |
| 运行产物完整性 | `wuyong-artifact-provenance` schemas/scripts |
| Code/business knowledge | Code Map and Business Map schemas/validators |
| Target architecture intent | 根级 `wuyong-architecture` Architecture Map contract, operation references and validator |

自动生成的 capability Registry 是投影，不是版本权威。历史架构进入 release notes 或 project-map changelog，不参与当前路由。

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
