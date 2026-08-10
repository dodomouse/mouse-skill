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
        └─ admitted Managed Workflow ─ Context / Runtime / Provenance
```

Skill 不再教授普通任务理解、计划、切片、接口设计、测试整理、环境诊断、普通 Review、并发判断或总结，也不把普通本地可逆操作包装成授权事件。当前任务直接授权必要的项目内读写、测试、构建、代码生成、支持文件和 task-owned process 生命周期；保留面只包括用户硬约束、真实仓库/no-touch/secret/外部风险边界、确定性证据、项目持久化、跨会话恢复、宿主 adapter、可复算地图和真实 artifact provenance。

Direct Execution 的并行目标是安全前提下缩短 wall-clock：普通非 trivial 工程任务默认进入 `adaptive-safe-overlap`，由强模型在 Scope Kernel 后原生判断 `ready_now`；可同时开始的只读调查、分离写路径和无资源冲突验证优先使用宿主 temporary subagents。路由关键词只是提示，不是 eligibility；宿主 capability 与 policy 分开投影，unavailable 时回退单 Agent、unknown 时保持 host-dependent。它只串行真实依赖边、共享写冲突和不可并发外部操作，不建立 task id、Context、Artifact 或第二套 scheduler。

## Public discovery

<!-- GENERATED PROJECTION: wuyong-skill-versions.md. -->

| Component | Current role | Default-loaded |
| --- | --- | --- |
| `wuyong-task-wizard` | 唯一任务生命周期入口 | yes，且只读这一份入口 |
| `wuyong-task-resume` | canonical project snapshot 只读恢复 | no |
| `wuyong-code-map` | 可复算代码图谱 | no |
| `wuyong-business-map` | source/claim/业务知识治理 | no |
| `wuyong-workflow-runtime` | Managed persistence/recovery/concurrency | no |

后三项保留 discoverable 是 Codex 当前领域触发可靠性的需要，不是公开菜单。普通用户仍只需 Wizard。

## Registered internal capabilities

<!-- GENERATED PROJECTION: wuyong-task-wizard/internal-modules/registry.json. -->

| Capability | Owner boundary |
| --- | --- |
| `wuyong-chrome-access` | 当前登录态浏览器与 credential-sensitive host adapter |
| `wuyong-diagram-designer` | renderer、validator、patcher |
| `wuyong-policy-enforcer` | 普通本地动作默认 allow；真实生产/凭据/费用/不可逆/仓库外边界输出 `allow|block|needs_user_decision` |
| `wuyong-verification-gate` | real command/oracle/final Git diff/risk-related mapping/review evidence |
| `wuyong-task-context` | snapshot、CAS、lease、resume、platform storage |
| `wuyong-task-init` | 用户显式项目初始化/刷新 |
| `wuyong-artifact-provenance` | managed artifact、trace、claim/source、integrity、proposal |
| `wuyong-skill-maintenance` | Registry/capability/version maintenance 与外置 Git relation |

普通 Direct Execution 不按任务类别加载任何 Module。内部能力只接受窄的显式、高风险或 Managed admission。

## Unregistered deterministic packages

```text
wuyong-task-wizard/internal-runtime/
  scope-lock/
  test-evidence/
  verification/
  foundation/
  execution-adapter/
```

它们是脚本、schema 和 host adapter，不是供用户选择或供普通路由读取的认知 Module。普通工程澄清直接使用当前对话，不建立 Decision Session、cryptographic-style receipt 或第二套持久生命周期。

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
