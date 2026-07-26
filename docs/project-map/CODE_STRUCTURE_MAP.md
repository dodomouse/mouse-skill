# 代码结构地图

本地图描述 Mouse Skill 仓库的稳定代码拓扑、入口、依赖方向和事实源。文件级精确清单以
Git 和 registry 为准；本文件不复制 1000 余个文件的易漂移目录树。

## 总体结构

```mermaid
flowchart TD
    U[用户或 Agent] --> E[README.md / AGENTS.md]
    E --> W[wuyong-task-wizard]
    W --> IR[internal-runtime]
    W --> IM[29 个 internal modules]
    W --> WR[wuyong-workflow-runtime]
    W --> DS[其他 6 个 discoverable skills]
    IR --> SG[Scope Lock]
    IR --> VG[Verification / Test Evidence]
    IM --> RF[Runtime Foundation]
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
| `wuyong-*/` 根目录 | 7 个可发现、可安装 Skill 源码 | 安装器、registry、测试 | Skill 实现源 | `E-SKILL-REGISTRY` | 已验证 |
| `wuyong-task-wizard/` | 唯一公开入口及内部执行支撑 | internal runtime/modules、路由、模板 | 任务生命周期实现源 | `E-WIZARD` | 已验证 |
| `wuyong-task-wizard/internal-runtime/` | Scope Lock、Test Evidence、Verification | 所有写任务和完成判定 | 确定性 Gate 实现 | `E-SCOPE`、`E-VERIFY` | 已验证 |
| `wuyong-task-wizard/internal-modules/` | 29 个按 route/phase 懒加载的内部能力 | Wizard、Managed Workflow | Module 实现源 | `E-MODULE-REGISTRY` | 已验证 |
| `wuyong-workflow-runtime/` | 显式复杂任务的持久化、恢复和有界循环 | Wizard、Runtime Foundation | Managed Workflow 实现源 | `E-WIZARD` | 已验证 |
| `scripts/` | registry、路由、安装、同步、检查和大量 selftest 入口 | 全仓验证、生成索引、CI | 根级自动化实现 | `E-VERIFY`、`E-TEST` | 已验证 |
| `test/`、`selftests/` | Python 契约测试、行为套件、固定 fixture | Verification Gate、CI | 测试事实源 | `E-TEST` | 已验证 |
| 各 Skill/Module 的 `scripts/`、`selftests/` | 组件局部实现和回归验证 | 根级检查编排 | 组件测试事实源 | `E-TEST` | 已验证 |
| `registry/`、`schemas/` | capability schema 和生成索引 | 路由一致性、能力发现 | 派生索引；非版本权威 | `E-CAPABILITY` | 已验证 |
| `install.sh`、`install.ps1`、`platform/` | 按平台安装 registry 中的 Skill | 用户 skill root | 安装入口 | `E-INSTALL` | 已验证 |
| `codexmgr/` | 本地 Codex 状态/队列 metadata 服务和管理前端；前端可创建、取消、重新排队 task metadata，但不直接执行工程动作 | 外部 `TASK_CONTEXT_ROOT` | 辅助控制面 | `E-CODEX-MGR` | 已验证 |
| `prompt-packs/`、`templates/`、`profiles/`、`playbooks/` | 可复用提示、模板、profile 和特定场景说明 | Wizard/internal modules | 支撑材料 | `E-WIZARD` | 已验证 |
| `docs/`、`skill-map.md`、`WUYONG_SKILL_CLUSTER.md` | 现行架构和维护说明 | AI/维护者 | 人工同步视图 | `E-ENTRY` | 已验证 |
| `external-projects/`、`upstream-audits/`、`EXTERNAL_SKILLS.md` | 第三方来源、审计和采纳结论 | no-vendor intake | 外部参考，不是执行源 | `E-EXTERNAL` | 已验证 |
| `codex_context/`、`codex_artifact/` | Managed Workflow 的 context 和 raw artifact | resume、evidence links | 运行产物 | `E-WIZARD` | 已验证 |
| `RELEASE_NOTES_*`、`output/` | 历史发布和报告 | 人工追溯 | 历史材料 | `E-ENTRY` | 已验证 |

## 可发现 Skill

版本 source of truth 是 `wuyong-skill-versions.md`，其次是各 Skill 的 `VERSION`。

| Skill | 版本 | 结构角色 | 主要实现路径 | 证据 |
| --- | --- | --- | --- | --- |
| `wuyong-task-wizard` | 3.3 | 唯一公开任务入口 | `wuyong-task-wizard/` | `E-SKILL-REGISTRY`、`E-WIZARD` |
| `wuyong-habit-ultra` | 1.1 | Ultra 并行偏好兼容 modifier | `wuyong-habit-ultra/` | `E-SKILL-REGISTRY` |
| `wuyong-code-map` | 0.9 | 确定性代码图谱领域能力 | `wuyong-code-map/` | `E-CODE-MAP` |
| `wuyong-business-map` | 0.4 | 业务知识治理领域能力 | `wuyong-business-map/` | `E-BUSINESS-MAP` |
| `wuyong-workflow-runtime` | 2.1 | Managed Workflow modifier | `wuyong-workflow-runtime/` | `E-SKILL-REGISTRY` |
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
| 确定性运行 Gate | `wuyong-task-wizard/internal-runtime/` | `scope-lock`、`test-evidence`、`verification` |
| 按需内部能力 | `wuyong-task-wizard/internal-modules/` | 29 个非 discoverable Module |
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
| `audit` | `wuyong-skill-auditor` |

置信度：`已验证`。证据：`E-MODULE-REGISTRY`。

## 依赖方向与不可倒置关系

```text
用户目标
  → wuyong-task-wizard
    → internal-runtime（授权/证据/完成 Gate）
    → 按需 internal modules
    → 可选 wuyong-workflow-runtime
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
- `wuyong-workflow-runtime` 和 modifier 必须回到 Wizard 生命周期。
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
流程，不改变“本工程可发现 Skill 只有 registry 中 7 项”的边界。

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
