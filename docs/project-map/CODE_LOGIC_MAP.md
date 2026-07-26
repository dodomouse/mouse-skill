# 代码逻辑地图

本地图描述跨模块的稳定执行逻辑。它关注入口、状态、数据与授权如何流动，不复制单个脚本的
实现细节。精确分支以当前源码和测试为准。

## 主任务生命周期

```mermaid
flowchart LR
    R[用户请求] --> IA[Instruction Analysis]
    IA --> RC[Risk Classification]
    RC --> AB[Authorization Boundary]
    AB --> SL[Scope Lock / read-only boundary]
    SL --> ED{Execution Decision}
    ED -->|普通任务| DE[Native Direct Execution]
    ED -->|显式复杂/恢复/loop| MW[Managed Workflow]
    DE --> DIFF{本任务 actual_changed_files 非空?}
    MW --> DIFF
    DIFF -->|是| CIR[Change Impact Review]
    DIFF -->|否| VG[最终 Verification Gate]
    CIR --> TARGET{目标是 Mouse Skill 本仓?}
    TARGET -->|是| MAP[同步工程地图 + CHANGELOG]
    TARGET -->|否| VG
    MAP --> VG
    VG --> PASS{Verification decision = pass?}
    PASS -->|否| FR[Final Reporting]
    PASS -->|是| PA{已授权发布?}
    PA -->|否| FR
    PA -->|是| PG[Publish + Human Ownership Gate]
    PG --> FR
```

主链置信度：`已验证`。证据：`E-WIZARD`、`E-SCOPE`、`E-VERIFY`。

## L01：请求归一化与执行决策

| 项 | 内容 |
| --- | --- |
| 输入 | 用户目标、目标仓库、读写意图、显式 modifier、风险边界 |
| 入口 | `$wuyong-task-wizard <task>` |
| 核心步骤 | 解析目标与 Acceptance → 风险/授权判断 → Direct 或 Managed → 测试/Review/并发决策 |
| 默认分支 | 原生强 Agent Direct Execution |
| 可选分支 | workflow、bounded loop、resume/takeover、真实独立 work units |
| 输出 | 执行范围、实际结果、验证证据、最终状态 |
| 失败边界 | 真实业务歧义、仓库外写入、凭据、生产、不可逆数据、付费服务、未授权 Git/发布 |

旧外部方法名称或直接 modifier 输入只做兼容归一化，不建立平行生命周期。route template
是内部执行投影，不是用户菜单。

置信度：`已验证`。证据：`E-WIZARD`、`scripts/wuyong_route_engine.py`。

## L02：写任务 Scope Lock

```text
create-session
  → 捕获真实 HEAD、Git -z 状态、Dirty Patch 指纹
  → 绑定 expected paths / no_touch / Acceptance / change budget
  → 首次写入
  → 若出现预期外路径：
       普通生产/非确定性支持文件 → authorize-expansion（必须已有用户授权）
       所有预期外路径 → authorize-path（必须发生在写入前）
  → audit-diff
  → 比较 actual changed files、claimed files、scope map、Dirty 原子与预算
```

状态与失败语义：

| 状态/原因 | 含义 |
| --- | --- |
| `in_scope` | 路径、授权、Dirty、预算和 Change Scope Map 一致 |
| `scope_expansion_required` | 普通生产或非确定性支持文件需要 Material Expansion 授权 |
| `needs_user_decision` | Dirty File 无法证明原 Patch 保留或授权不完整 |
| `changed_file_claim_mismatch` | 调用者声明与真实 Git Diff 不一致 |
| `blocked` | no-touch、未授权写入、非法 reason/source 或其他不变量失败 |

地图维护文件属于 `AGENTS.md` 已授权的持续伴随范围：后续任务必须在第一次写入前，把
`docs/project-map/CHANGELOG.md` 和受影响地图放入初始 Scope Lock，不能事后补授权。

置信度：`已验证`。证据：`E-SCOPE`、`AGENTS.md`。

## L03：Direct Execution

```text
调查 → 只读结果或最小必要修改
  → 本任务 actual_changed_files 为空：验证只读 Acceptance → 报告
  → 本任务 actual_changed_files 非空：Diff/影响审查
      → 目标为 Mouse Skill 本仓：同步工程地图和 CHANGELOG
      → 其他目标仓库：服从该仓自己的地图/文档合同
    → 最终范围/验证 Gate
      → 非 pass：直接报告
      → pass：按用户授权决定是否发布 → 报告
```

不创建任务号、持久化 context/artifact、完整 Slice Contract、worktree 或例行 reviewer；
不逐阶段询问是否继续。普通只读分析、healthcheck、单 bug、小功能、单模块、文档和清晰的
中等任务走此链。

关键不变量：

- 读取可为理解任务扩展，写入只能覆盖 Acceptance 和必要伴随修改；
- 相邻问题不转为当前任务；
- 行为修改必须有测试、可信替代证据或明确 waiver；
- 最终状态来自 Verification Gate，不来自自评。

置信度：`已验证`。证据：`E-WIZARD`、`E-ENTRY`。

## L04：Managed Workflow

```text
显式 workflow / loop / resume / 多阶段长任务 / 多个独立 work units
  → 编译 active-slice runtime contract
  → 在 IMPLEMENTATION_ROOT 初始化 CONTEXT_ROOT / ARTIFACT_ROOT
  → 物化 work unit、ownership、依赖、assignment identity
  → Runtime Foundation 执行受限 primitives / delegation / isolation
  → 持久化状态、Failure Fingerprint、证据链接
  → 有界恢复与 unknown outcome reconciliation
  → 聚合 evidence 和本任务 actual_changed_files
  → 有任务 Diff：执行 Change Impact Review；若目标为 Mouse Skill 本仓，同步工程地图和 CHANGELOG
  → 无任务 Diff：跳过地图写入
  → 最终 Verification Gate
  → 非 pass：直接 Final Reporting
  → pass：按用户授权决定是否发布，再 Final Reporting
```

该详细路径与本文件主生命周期使用同一套 Change Impact Review、地图同步和最终 Gate 语义。

循环上限：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

并发只允许 owned paths 无冲突、依赖已满足、无共享写状态的独立 work units。Worker 不
commit、不 push，不拥有完成权限；没有真实 delegation 能力时自动降级为单 Agent。

置信度：`已验证`（合同和静态实现）；真实宿主 delegation 是否可用取决于运行环境。
证据：`E-WIZARD`、`wuyong-workflow-runtime/`、`E-MODULE-REGISTRY`。

## L05：Verification Gate

```text
pre-verification audit-diff
  → status 必须 in_scope
  → 运行与 Acceptance 匹配的 test/lint/typecheck/build/healthcheck
  → 检查完整输出和退出码
  → post-verification audit-diff
  → task_diff_sha256 和文件状态必须保持一致
  → Acceptance-Evidence mapping
  → pass | partial | blocked | unverified | waived_by_user
```

阻断条件包括：

- actual/claimed Changed Files 不一致；
- 未映射文件、no-touch、未授权 Dirty File 或 Material Expansion；
- 验证命令生成、删除、重命名或改写任务文件；
- 测试通过但任务要求的 build/其他验收失败；
- 只有计划、cache、worker 报告、自审或 checklist，没有实际命令证据。

根级 `scripts/run_all_checks.py` 提供 `quick`、`current-install`、`full` 和
`full-install` 编排，但具体任务应选择与风险相匹配的命令。

置信度：`已验证`。证据：`E-VERIFY`、`E-TEST`。

## L06：Change Impact Review 与地图同步

只有 Scope Session 计算出的本任务 `actual_changed_files` 非空时才进入本链；任务前已有的
无关 Dirty Patch 不计入本任务 Diff。只读分析、无写入 healthcheck 和其他无任务 Diff 的
任务不写地图或 `CHANGELOG.md`。

```text
真实 Diff
  → 检查每个 hunk 是否映射 Acceptance
  → 判断结构/逻辑/业务地图影响
  → 更新受影响地图
  → 无正文影响时记录理由
  → 追加 docs/project-map/CHANGELOG.md
  → 最终 Scope Audit 和 Verification Gate
  → 若已授权则执行发布
  → Final Reporting 汇总真实结果
```

地图只接受当前事实；静态候选、AI 推断和未运行测试不能升级为“已验证”。地图更新本身也
必须进入 actual changed files、Scope Map 和最终 commit package。本目录同步合同仅适用于
Mouse Skill 本仓维护；Wizard 修改其他目标仓库时服从目标仓库自己的 `AGENTS.md` 或同类
合同，不得把本仓地图路径扩展到其他仓库。

置信度：`已验证`（仓库维护合同）。证据：`AGENTS.md`、本目录 `README.md`。

## L07：Skill 注册与能力索引

```text
新增/修改 wuyong-* Skill
  → SKILL.md + VERSION + skill.capability.json
  → 更新 wuyong-skill-versions.md
  → validate_skills / version verify / capability validate
  → build_skill_capability_registry.py --check
  → trigger/routing consistency selftests
  → registry/wuyong-skill-capabilities.json（派生）
```

内部 Module 使用 `MODULE.md`、`module.capability.json` 和
`internal-modules/registry.json`，不进入 discoverable Skill registry。

版本 registry 是 source of truth，生成索引不能反向拥有版本权威。

置信度：`已验证`。证据：`CUSTOM_SKILL_SPEC.md`、`E-SKILL-REGISTRY`、
`E-MODULE-REGISTRY`、`E-CAPABILITY`。

## L08：跨平台安装

```text
根 install.*
  → 平台分派 macOS / Linux / Windows
  → 可选外部依赖 bootstrap / migrated-visible-skill guard
  → 从 wuyong-skill-versions.md 解析 names
  → 对每个 Skill 调用平台 installer
  → link（默认）或 copy 到目标 skill root
  → current-install version verify
```

scope：

- `user`：默认 `~/.agents/skills` 或 `AISKILL_SKILLS_ROOT`；
- `codex-home`：显式安装到 `CODEX_HOME/skills`；
- `repo`：只给 repo-local guidance，不自动写本仓库。

失败边界：registry/源码不一致、缺平台 installer、Python 3 不可用、迁移项需要人工审查、
外部依赖冲突或安装后版本不一致。

置信度：`已验证`。证据：`E-INSTALL`、安装 selftest。

## L09：Commit 与 Push

```text
用户显式授权 commit/push
  → Verification Gate PASS
  → Human Ownership / package scope review
  → 精确 stage 本任务文件
  → commit 到 main（本仓政策）
  → native git push
  → 检查本地 HEAD 与远端结果
  → Final Reporting 汇总 commit SHA、push 结果或发布失败
```

默认不创建分支、不 commit、不 push；本仓维护提交必须位于 `main`，除非用户显式授权其他
分支。永久禁止 force push。任务前无关 Dirty File 不得进入 package。

置信度：`已验证`。证据：`E-ENTRY`、`E-WIZARD`。

## L10：CodexMgr 本地状态逻辑

```text
本地 Codex 进程/客户端
  → codexmgr CLI 或 loopback API
  → SQLite migrations / schema snapshot
  → process、queue、progress、result、command metadata
  → React/Vite 展示状态，并创建、取消或重新排队 task metadata
```

CodexMgr 前端和 API 可以修改队列 metadata，包括创建、取消和重新排队 task；这些状态写入
不等于执行对应任务。CodexMgr 不直接执行 shell、git、browser、write_file、test、commit
或 push；队列项不是执行授权。数据库不保存 raw agent output、secret、cookie、token、
私钥、terminal transcript、trace payload 或 screenshot payload。真实 delegation
authority 只能来自宿主 attestation，不能由 CLI/JSON/SQLite 字段伪造。

置信度：`已验证`（静态合同与实现存在）；本地图未执行 CodexMgr 运行 smoke。
证据：`E-CODEX-MGR`。

## L11：外部资料与能力治理

```text
外部网页/项目/Skill/工具
  → source metadata + short summary
  → claim/adoption matrix
  → already-covered / extend / external-install-only / reject / defer
  → 不 vendor 第三方源码、prompt、installer、plugin metadata
```

公开资料、内部资料、静态代码、运行证据和业务确认必须保持 evidence level 与 usage scope
边界。未验证 claim 进入验证缺口，不能写成确定能力。

置信度：`已验证`。证据：`E-EXTERNAL`、`E-BUSINESS-MAP`。

## 核心状态与对象

| 对象 | 产生者 | 消费者 | 权威边界 |
| --- | --- | --- | --- |
| Scope Session | `scope_guard.py create-session` | authorize/audit/Verification | 临时、仓库外；绑定真实 Git 基线 |
| Slice/Work Unit | Workflow Runtime | Runtime Foundation、Verification | 只在 Managed Workflow；不等于完成 |
| Evidence | 测试、日志、trace、静态扫描 | Verification/Review | raw 进 ARTIFACT_ROOT，summary/context 只存链接 |
| Verification Decision | Verification Gate | Final Reporting、Publish Gate | 唯一完成依据 |
| Skill Registry | `wuyong-skill-versions.md` | 安装、校验、索引生成 | 可发现 Skill 版本权威 |
| Module Registry | `internal-modules/registry.json` | loader、能力索引 | 内部 Module 清单权威 |
| CodexMgr metadata | CodexMgr backend | 本地 UI/CLI | 观察和队列 metadata，不授予执行权 |
| 工程地图 | 当前源码/registry 的人工维护投影 | AI/维护者 | 导航与影响审查，不替代事实源 |

## 逻辑更新触发器

发生以下任一变化时必须更新本文件：

- Wizard 六职责、Direct/Managed 分流或 route normalization 改变；
- Scope Lock、Policy、Git Dirty、Material Expansion 或 no-touch 语义改变；
- Workflow 状态、恢复上限、work unit、delegation 或 Runtime Foundation 合同改变；
- Verification、Review、完成状态或 publish gate 改变；
- Skill 注册、安装、生成索引或外部能力治理流程改变；
- CodexMgr 的执行/安全边界或持久化逻辑改变；
- 新增跨组件状态流、数据流或失败语义。
