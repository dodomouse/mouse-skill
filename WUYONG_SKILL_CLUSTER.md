# Wuyong Skill Cluster

当前架构投影。机器事实以公开版本 Registry、内部 Module Registry、capability metadata、源码和测试为准；本文件不复制字段级合同。

## Design boundary

```text
Native GPT-5.6 Sol+ engineering
        │
        ▼
Wizard: instruction / risk / authorization / admission / verification / report
        │
        ├─ Direct Execution ─ native single/temporary agents + Git/Verification ─ zero persistence
        │
        └─ admitted Managed Workflow ─ Context / Runtime / Provenance / Decision Graph
```

Skill 不再教授普通任务理解、计划、切片、接口设计、测试整理、环境诊断、普通 Review、并发判断或总结，也不把普通本地可逆操作包装成授权事件。当前任务直接授权必要的项目内读写、测试、构建、代码生成、支持文件和 task-owned process 生命周期；保留面只包括用户硬约束、真实仓库/no-touch/secret/外部风险边界、确定性证据、项目持久化、跨会话恢复、宿主 adapter、可复算地图和真实 artifact provenance。

Direct Execution 的并行目标是安全前提下缩短 wall-clock：每次 Wizard 激活都必须启用 multi-agent，initial scope 后立即物化并启动至少一个安全 helper；trivial 任务使用最小只读 helper。blocking readonly helper 同样先请求，只有 Host 已观察到的 requested helper 才成为 consumer-edge wait target。分离写路径可并行，精确 resource-conflict writer ID 或共享写冲突只冻结相关 writer；宿主 unavailable 时显式回退单 Agent，unknown 时必须轻量 probe。整个 task tree 同时最多 5 个 agents（Main 计入，helpers/workers 合计最多 4 个），Direct、Managed、verification 与 nested spawn 共用 Host live-count slot。该能力不建立 task id、Context、Artifact 或第二套 scheduler。Wizard 最终用户报告在所有动作结束后采样 Host-local clock，并以带 UTC offset 的系统时间作为最后一行。

方案讨论保持独立判断：用户判断与假设是待验证 claim，不是默认事实。Agent 以事实、可复现实证、约束和权衡检验前提，指出反例、隐含成本与更优替代方案；禁止谄媚、拍马屁、迎合式同意和无证据赞美，但不为反对而反对。除非目标有歧义、不安全或未授权，不得借挑战前提改写用户目标。

明确 diagram intent 命中时，Wizard 安装包内的确定性 route engine 才产生 diagram
`optional_modules`，activation bridge 从 internal registry 解析并 lazy-load 现有
`wuyong-diagram-designer` Capability / Facade / Adapter，再通过稳定 public CLI 使用独立安装的
Archify Engine。普通任务和否定绘图请求在 route 阶段保持零 facade、零 Archify probe。Archify 拥有 Typed IR、schema、layout、
routing、rendering、viewer 与 diagram-specific validation；mouse-skill 只负责 task routing、input/output
adaptation、engine probe/invocation、receipt normalization、policy/verification integration 和显式 legacy
compatibility。Adapter 不是新 Module，也不依赖 Artifact Provenance；Direct receipt 是当前任务的
ephemeral engine evidence，admitted Managed 才可由既有 provenance/runtime owner 持久化。Engine PASS
永远不能自动升级为 task PASS，普通非 diagram route 不探测 Archify。

## Public discovery

<!-- BEGIN GENERATED: public-capabilities -->
<!-- SOURCE OF TRUTH: wuyong-skill-versions.md + skill.capability.json. DO NOT EDIT. -->

| Component | Invocation |
| --- | --- |
| `wuyong-task-wizard` | `USER_ENTRY+MODEL_DISCOVERABLE` |
| `wuyong-task-resume` | `USER_ENTRY` |
| `wuyong-code-map` | `USER_ENTRY+MODEL_DISCOVERABLE` |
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
| `wuyong-diagram-designer` | `INTERNAL_ONLY` | `communication-artifact-adapter` |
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
  graph-ir/
  decision-graph/
  test-evidence/
  verification/
  foundation/
  execution-adapter/
```

它们是脚本、schema 和 host adapter，不是供用户选择或供普通路由读取的认知 Module。`decision-graph/` 只在 admitted Managed Workflow 存在实质工程 Decision，或明确读取既有 precedent/impact/trace 时按需加载；canonical owner 提交后由 Wizard/host 组合 adapter 记录不可变 Decision 与关系，并从这些记录重建非权威投影。无实质 Decision 时不创建图文件；普通工程澄清仍直接使用当前对话，不恢复已退役的 Decision Session、cryptographic-style receipt 或第二套持久生命周期。

## Canonical ownership

| Concern | Single source |
| --- | --- |
| Wizard six responsibilities | `wuyong-task-wizard/SKILL.md` |
| Public versions | `wuyong-skill-versions.md` fenced JSON |
| Internal lazy routes | `wuyong-task-wizard/internal-modules/registry.json` |
| Scope | `internal-runtime/scope-lock/README.md` + schema/scripts |
| Policy | `wuyong-policy-enforcer` schema + `policy_engine.py` |
| Verification | `wuyong-verification-gate` + canonical runtime/test-evidence |
| Workflow persistence | `wuyong-workflow-runtime` contracts |
| Engineering Decision records and causal projection | `internal-runtime/decision-graph` schema/runtime + post-commit managed adapter；其他对象仍归各自 owner |
| Snapshot/resume | `wuyong-task-context` contracts and platform adapters |
| Artifact/provenance | `wuyong-artifact-provenance` schemas/scripts |
| Code/business knowledge | Code Map and Business Map schemas/validators |

自动生成的 capability Registry 是投影，不是版本权威。历史架构进入 release notes 或 project-map changelog，不参与当前路由。

## Platform state

POSIX 和 Windows secure snapshot 都受支持。POSIX 使用 anchored `dir_fd`；Windows 使用 verified-parent handles、reparse rejection、named mutex 和 handle-based replace。Resume、Wizard、capability metadata 和 tests 必须从同一实现事实投影；不允许保留“Windows 总是 unsupported”的旧叙事。

Resume 省略 task id 时按 active lease、workflow/run identity、branch/worktree 与 latest valid
incomplete 的 deterministic dominance 自动选择；正常 workspace drift 自动 reconciliation。
Managed Workflow admission 已经授权正常 project-local snapshot/context/artifact 写入，不建立逐次
用户确认。secure path、CAS、lease 与并发 ownership 仍是确定性边界。

## Removed lifecycle layers

- 退役的公开 modifier、facade 和独立别名目录；
- 固定角色、固定并发编组、worker prompt/bus 和历史 planning lifecycle；
- 普通认知方法论、重复控制门禁和重复知识/evidence 路由层；
- 已并入 Code Map 或 Business Map 的独立摄取与前端映射 Module。

兼容只存在于一个 telemetry-free legacy normalization JSON，不恢复目录、安装项、状态机或 artifact。
