# 代码结构地图

本地图描述 Mouse Skill 仓库的稳定代码拓扑、入口、依赖方向和事实源。文件级精确清单以
Git 和 registry 为准；本文件不复制 1000 余个文件的易漂移目录树。

## 总体结构

```mermaid
flowchart TD
    U[用户或 Agent] --> E[README.md / AGENTS.md]
    E --> W[wuyong-task-wizard]
    W --> IR[internal-runtime]
    W --> IM[30 个 internal modules]
    W --> WR[wuyong-workflow-runtime]
    WR --> TC[internal wuyong-task-context]
    W --> V9[V9 route packet]
    WR --> ADM[Managed admission decision]
    V9 --> CA[checkpoint admission v1]
    ADM --> CA
    CA --> CD[checkpoint driver v3]
    STATE --> CD
    CD --> WB[自动物化 workflow checkpoint binding v1]
    CD --> AUTH[ManagedCheckpointAuthorization]
    WB --> AUTH
    AUTH --> TC
    TC --> SNAP[task namespace snapshot v4/current-context.md]
    WR --> STATE[canonical workflow-state.json]
    SNAP -. 每次引用复验 .-> STATE
    W --> DS[其他 7 个 discoverable skills]
    RES[wuyong-task-resume] --> W
    RES -. 只读校验 .-> SNAP
    IR --> DG[Decision Gate]
    IR --> SG[Scope Lock]
    IR --> VG[Verification / Test Evidence]
    IM --> RF[Runtime Foundation]
    IM --> PI[wuyong-task-init]
    PI --> CM[wuyong-code-map]
    PI --> BM[wuyong-business-map]
    REG[wuyong-skill-versions.md] --> DS
    REG --> W
    MREG[internal-modules/registry.json] --> IM
    CAP[capability metadata] --> GREG[registry 生成索引]
    TEST[test / selftests] --> VG
    INST[install + platform] --> W
    INST --> DS
    MGR[codexmgr] --> CTX[TASK_CONTEXT_ROOT metadata]
```

置信度：`已验证`。证据：`E-ENTRY`、`E-SKILL-REGISTRY`、`E-MODULE-REGISTRY`、
`E-WIZARD`、`E-INSTALL`。

## 顶层区域

| 区域 | 主要职责 | 依赖/下游 | 权威性 | 证据 | 置信度 |
| --- | --- | --- | --- | --- | --- |
| `README.md`、`AGENTS.md` | AI 导航、仓库级执行合同 | 所有维护任务 | 当前入口规范 | `E-ENTRY` | 已验证 |
| `wuyong-*/` 根目录 | 8 个可发现、可安装 Skill 源码 | 安装器、registry、测试 | Skill 实现源 | `E-SKILL-REGISTRY` | 已验证 |
| `wuyong-task-wizard/` | 唯一公开入口及内部执行支撑 | internal runtime/modules、路由、模板 | 任务生命周期实现源 | `E-WIZARD` | 已验证 |
| `wuyong-task-wizard/internal-runtime/` | Task-bound Decision Gate、Scope Lock、Test Evidence、Verification | 关键用户决定、所有写任务和完成判定 | 任务/仓库身份、Session 生命周期与确定性 Gate 实现 | `E-WIZARD`、`E-SCOPE`、`E-VERIFY` | 已验证 |
| `wuyong-task-wizard/internal-modules/` | 30 个按 route/phase 懒加载的内部能力 | Wizard、Managed Workflow | Module 实现源 | `E-MODULE-REGISTRY` | 已验证 |
| `wuyong-workflow-runtime/` | admission 后的复杂任务持久化、恢复和有界循环 | Wizard、Task Context、Runtime Foundation | Managed Workflow 实现源 | `E-WIZARD` | 已验证 |
| `scripts/` | registry、路由、安装、同步、检查和大量 selftest 入口 | 全仓验证、生成索引、CI | 根级自动化实现 | `E-VERIFY`、`E-TEST` | 已验证 |
| `test/`、`selftests/` | Python 契约测试、行为套件、固定 fixture | Verification Gate、CI | 测试事实源 | `E-TEST` | 已验证 |
| 各 Skill/Module 的 `scripts/`、`selftests/` | 组件局部实现和回归验证 | 根级检查编排 | 组件测试事实源 | `E-TEST` | 已验证 |
| `registry/`、`schemas/` | capability schema 和生成索引 | 路由一致性、能力发现 | 派生索引；非版本权威 | `E-CAPABILITY` | 已验证 |
| `install.sh`、`install.ps1`、`platform/` | 按平台安装 registry 中的 Skill | 用户 skill root | 安装入口 | `E-INSTALL` | 已验证 |
| `codexmgr/` | 本地 Codex 状态/队列 metadata 服务和管理前端；前端可创建、取消、重新排队 task metadata，但不直接执行工程动作 | 外部 `TASK_CONTEXT_ROOT` | 辅助控制面 | `E-CODEX-MGR` | 已验证 |
| `prompt-packs/`、`templates/`、`profiles/`、`playbooks/` | 可复用提示、模板、profile 和特定场景说明 | Wizard/internal modules | 支撑材料 | `E-WIZARD` | 已验证 |
| `docs/`、`skill-map.md`、`WUYONG_SKILL_CLUSTER.md` | 现行架构和维护说明 | AI/维护者 | 人工同步视图 | `E-ENTRY` | 已验证 |
| `external-projects/`、`upstream-audits/`、`EXTERNAL_SKILLS.md` | 第三方来源、审计和采纳结论 | no-vendor intake | 外部参考，不是执行源 | `E-EXTERNAL` | 已验证 |
| `codex_context/<project_slug>/tasks/<task_id>/snapshot/` | admitted Managed Workflow 的唯一 current snapshot | Task Context、resume | 运行产物；每任务只保留 `current-context.md` | `E-WIZARD` | 已验证 |
| `wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/windows_snapshot_storage.py` | canonical v4 snapshot 的 Windows 安全存储 adapter | `project_context_snapshot.py` | `NtCreateFile` verified-parent 相对打开、reparse rejection、祖先句柄固定、named mutex、handle-based atomic rename | `E-WIZARD`、`E-TEST` | Windows 已验证 |
| `wuyong-workflow-runtime/templates/*checkpoint*.schema.json` | checkpoint admission v1 与 workflow binding v1 exact schema | bridge、driver、Task Context | project/root/task/route/slice/intent/decision 与 workflow/run/state 绑定合同；binding 由 driver 从 canonical state/admission 自动物化 | `E-WIZARD` | 合同已验证 |
| `ManagedCheckpointAuthorization` | checkpoint driver v3 自动物化并校验 route/admission/binding/state 后产生的 snapshot write API receipt | checkpoint driver、snapshot engine | `--workflow-binding` 仅作可选 exact 审计；receipt 不可序列化/持久化，绑定完整 identity，仅是 accidental-misuse guard，不是同进程 security capability | `E-WIZARD` | 合同已验证 |
| `codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json` | Managed Workflow 的 canonical state artifact | Task Context resume/list/validate、Workflow Runtime | 顶层 workflow/run/slice 与 path/bytes digest 经 workflow binding、admission、snapshot/receipt 链校验 | `E-WIZARD` | 合同已验证 |
| `codex_artifact/` | Managed Workflow 的 raw evidence/artifact | Evidence Links、Verification | 原始运行产物；不得嵌入 Markdown context | `E-WIZARD` | 已验证 |
| `RELEASE_NOTES_*`、`output/` | 历史发布和报告 | 人工追溯 | 历史材料 | `E-ENTRY` | 已验证 |

## 可发现 Skill

版本 source of truth 是 `wuyong-skill-versions.md`，其次是各 Skill 的 `VERSION`。

| Skill | 版本 | 结构角色 | 主要实现路径 | 证据 |
| --- | --- | --- | --- | --- |
| `wuyong-task-wizard` | 3.10 | 唯一公开任务入口；分支/PR 红线由 Decision Gate、Route Engine 与 Policy Enforcer 共同约束 | `wuyong-task-wizard/` | `E-SKILL-REGISTRY`、`E-WIZARD` |
| `wuyong-task-resume` | 0.1 | 唯一公开工程任务恢复别名；只读归一化回 Wizard | `wuyong-task-resume/` | `E-SKILL-REGISTRY`、`E-WIZARD` |
| `wuyong-habit-ultra` | 1.1 | Ultra 并行偏好兼容 modifier | `wuyong-habit-ultra/` | `E-SKILL-REGISTRY` |
| `wuyong-code-map` | 0.9 | 确定性代码图谱领域能力 | `wuyong-code-map/` | `E-CODE-MAP` |
| `wuyong-business-map` | 0.4 | 业务知识治理领域能力 | `wuyong-business-map/` | `E-BUSINESS-MAP` |
| `wuyong-workflow-runtime` | 2.3 | Managed Workflow modifier；Foundation assignment identity 端到端绑定 | `wuyong-workflow-runtime/` | `E-SKILL-REGISTRY` |
| `wuyong-loop-task` | 0.3 | bounded-loop 兼容 modifier | `wuyong-loop-task/` | `E-SKILL-REGISTRY` |
| `wuyong-check-version` | 0.2 | 外置能力版本关系只读检查 | `wuyong-check-version/` | `E-SKILL-REGISTRY` |

共同结构合同：

```text
wuyong-<name>/
├── SKILL.md
├── VERSION
├── skill.capability.json
├── references/      # 可选
├── scripts/         # 可选
├── templates/       # 可选
└── selftests/       # 可选
```

置信度：`已验证`。证据：`CUSTOM_SKILL_SPEC.md`、`E-SKILL-REGISTRY`。

## Wizard 内部结构

### 稳定分层

| 层 | 路径 | 职责 |
| --- | --- | --- |
| 公开合同 | `wuyong-task-wizard/SKILL.md` | 六职责、Direct/Managed 判定、授权和完成规则 |
| 路由与入口脚本 | `wuyong-task-wizard/scripts/`、`scripts/wuyong_route_engine.py` | route normalization、内部模块加载、平台自检 |
| 确定性运行 Gate | `wuyong-task-wizard/internal-runtime/` | `decision-gate`、`scope-lock`、`test-evidence`、`verification` |
| 按需内部能力 | `wuyong-task-wizard/internal-modules/` | 30 个非 discoverable Module |
| Schema | `wuyong-task-wizard/schemas/` | Wizard 输入、验证和运行合同 |
| 参考与模板 | `wuyong-task-wizard/references/`、`templates/` | 路由矩阵、风险、输出骨架 |
| 组件自检 | `wuyong-task-wizard/selftests/` | Wizard 层回归 fixture |

### 内部 Module 按角色分组

以下分组来自 `internal-modules/registry.json`，Module 的精确版本、route、依赖和文件清单以该
registry 及各 `module.capability.json` 为准。

| 角色 | Module |
| --- | --- |
| `task-intake` | `wuyong-frontend-business-map`、`wuyong-hmex-intake`、`wuyong-interface-designer`、`wuyong-slice-contract`、`wuyong-testcase-normalizer`、`wuyong-vertical-slice-planner` |
| `execution-mode` | `wuyong-habit`、`wuyong-habit-full`、`wuyong-habit-lite`、`wuyong-task-context`、`wuyong-task-playdown` |
| `execution-support` | `wuyong-chrome-access`、`wuyong-codereview`、`wuyong-operation-guardrails`、`wuyong-runtime-execution` |
| `internal-support` | `wuyong-ci-adapter`、`wuyong-context-budgeter`、`wuyong-environment-doctor`、`wuyong-policy-enforcer`、`wuyong-runtime-foundation`、`wuyong-runtime-trace` |
| `evidence-knowledge` | `wuyong-closeout-sync`、`wuyong-correction-memory`、`wuyong-evidence-guardian`、`wuyong-external-reference-intake`、`wuyong-knowledge-distiller`、`wuyong-knowledge-router` |
| `communication-artifact` | `wuyong-diagram-designer` |
| `project-initialization` | `wuyong-task-init` |
| `audit` | `wuyong-skill-auditor` |

置信度：`已验证`。证据：`E-MODULE-REGISTRY`、`E-PROJECT-INIT`。

## 依赖方向与不可倒置关系

```text
用户目标
  → wuyong-task-wizard
    → internal-runtime（关键决策/授权/证据/完成 Gate）
    → 按需 internal modules
      → project-init 时 internal wuyong-task-init
        → initialize / refresh / validate
        → 组合 wuyong-code-map / wuyong-business-map 的既有合同
    → 可选 wuyong-workflow-runtime
      → admitted persistence 时 internal wuyong-task-context
        → checkpoint admission v1 + canonical workflow state
          → checkpoint driver v3 自动物化 workflow checkpoint binding v1
          → 可选 --workflow-binding 只作 exact 一致性审计
        → authorize_managed_checkpoint(...bound identities...)
          → ManagedCheckpointAuthorization
→ save_snapshot(..., authorization=receipt)
→ 平台安全存储分派（POSIX dir_fd/flock 或 Windows verified-parent handles/named mutex）
→ codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md（新写 v4；v3 只读并仅可 bound CAS 迁移）
        → codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json
      → internal wuyong-runtime-foundation

wuyong-skill-versions.md
  → 根级 Skill 源码 / VERSION
  → 安装器发现
  → registry/wuyong-skill-capabilities.json（派生）

internal-modules/registry.json
  → Module 源码 / module.capability.json
  → registry/wuyong-internal-module-capabilities.json（派生）

源码和合同
  → test / selftests
  → scripts/run_all_checks.py
  → Verification Gate
```

关键不变量：

- 生成 registry 不能反向覆盖版本 source of truth。
- internal module 不得变成第二个公开 Skill 入口。
- Decision Gate 位于 `internal-runtime`，不是公开 Skill 或第 31 个 Module；
  `task_bound_gate.py` 用固定仓库外任务索引把 Session、10 次上限与生命周期绑定可信任务
  身份，用户交互上限与 workflow iteration 分离。
- Scope Contract v2 把语义 in/out 与 expected paths/roots/no_touch 分离，可信 Decision
  receipt 只在首次写入前更新既有 Session；`wuyong-codereview/scripts/review_bundle.py`
  固定真实 Diff 后调用 Task / Scope Compliance，与全局系统风险审查独立。
- Scope Lock 的 canonical 实现位于 `internal-runtime/scope-lock/`；Runtime Foundation
  中的 `scope_guard.py` / `git_scope.py` 是由 `scripts/sync_scope_guard_runtime.py`
  生成并校验哈希的部署副本。
- `wuyong-task-init` 只编排项目级 `initialize|refresh|validate`；项目画像、scope policy、
  代码地图或业务知识候选不授予当前或未来写权限，各写入目标仍需独立授权。
- `wuyong-task-init` 的 Business Map bootstrap 从 `wuyong-business-map` 权威模板和枚举
  动态派生，不维护第二套知识库字段；项目产物 schema 与 37 项临时目录 E2E 是其结构和
  失败语义的直接事实源。
- `wuyong-workflow-runtime` 和 modifier 必须回到 Wizard 生命周期。
- Direct/non-managed 与 Managed `control-only` 是仅有的成功 no-op，均不得加载 Task
  Context 或创建 snapshot；`blocked|route-not-ok` 是失败且零写。route 名称本身不是
  持久化授权。
- snapshot write authority 只能由 V9 managed route + admission 生成的
  checkpoint admission v1，以及 driver v3 从 canonical state/admission 自动物化并
  验证的 workflow binding v1 产生的
  `ManagedCheckpointAuthorization` 提供；CLI/JSON、低层 direct save、非工厂 receipt、
  non-managed snapshot 或 project/task/root/route/admission/workflow/run/slice/state
  任一绑定不一致必须拒绝。
- `--workflow-binding` 只是可选 exact 一致性审计输入；生产调用方不负责手工构造
  binding，提供的审计对象与 driver 派生结果不一致时 fail closed。
- admitted Managed Workflow 每个 task 只有一份
  `snapshot/current-context.md`；新写 v4，v3 只允许 read/list/validate，并且仅可在新
  bound receipt + revision/full-digest CAS 下迁移成 v4；快照不拥有完成权限。
- 每次 resume/list/validate 都用 `O_NONBLOCK|O_NOFOLLOW` anchored descriptor 重新打开
  current snapshot 与 canonical workflow state，执行类型、读取前后 identity 复验；
  state 另执行 16 MiB 上限和 SHA-256 重算；state 顶层 workflow/run/slice 与
  canonical path/bytes digest 通过 binding/admission/snapshot/receipt 链防止跨
  project/task/route/slice/workflow/run/state namespace 重放。
- domain-separated SHA-256 是无密钥完整性绑定，不是签名/HMAC，也没有 nonce/freshness
  语义；同一 exact binding 的旧 packet 与能整体重写输入的攻击者不由 hash 单独解决，
  还依赖 secure revalidation、进程内 receipt、CAS 或额外可信 attestation。
- receipt 是 fail-closed API discipline / accidental-misuse guard，不是同进程
  tamper-resistant capability；任意同进程 Python introspection / `object.__setattr__`
  属于信任边界内并可能绕过封装。
- 完成态必须通过双重 authority：workflow runtime 的 `closed_done` / `done` 与 snapshot
  `status=completed|closed`、validation pass/completed、pending 与 blockers 为空且
  acceptance matrix 全部 pass 必须同时成立。
- Worker、CodexMgr、cache、计划和地图都不能拥有完成权限。
- runtime context/artifact 不得成为源码或长期业务知识的默认事实源。

## 安装结构

```text
install.sh / install.ps1
  → platform/<os>/install.*
    → 读取 wuyong-skill-versions.md
      → 逐项调用 <skill>/scripts/<os>/install.*
        → 用户级 ~/.agents/skills（默认）
        → CODEX_HOME/skills（显式 scope）
```

默认安装发现来源必须是 registry，不能硬编码 Skill 数量或名称。外部依赖 bootstrap 是相邻
流程，不改变“本工程可发现 Skill 只有 registry 中 8 项”的边界。

置信度：`已验证`。证据：`E-INSTALL`、`E-SKILL-REGISTRY`、安装 selftest。

## 测试与验证结构

| 层级 | 路径/入口 | 覆盖目标 |
| --- | --- | --- |
| 根级编排 | `scripts/run_all_checks.py` | quick/current-install/full/full-install |
| 根级 Python 测试 | `test/` | 核心合同、平台、Scope Lock、runtime、外部依赖 |
| 跨组件 fixture | `selftests/` | route、prompt、context、cluster flow |
| Skill 自检 | `wuyong-*/selftests/`、`wuyong-*/scripts/self-test.*` | 单 Skill 协议和端到端行为 |
| Module 自检 | `wuyong-task-wizard/internal-modules/*/selftests/` | 内部工具协议 |
| CI | `.github/workflows/ci.yml` | 仓库远端验证编排 |

静态存在测试不代表实际覆盖已经执行；完成证据仍取决于当前任务真实运行的命令和退出状态。

## 结构更新触发器

发生以下任一变化时必须更新本文件：

- 根级目录、Skill 或 Module 新增、删除、移动、内外部转换；
- 公开入口、安装入口、验证入口或事实源变化；
- registry/schema/生成索引的依赖方向变化；
- Wizard、Workflow Runtime、Runtime Foundation 的所有权边界变化；
- CodexMgr、测试层或运行产物位置变化；
- 新增重要跨层依赖，或上述“不变量”变化。
