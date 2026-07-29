# 代码逻辑地图

本地图描述跨模块的稳定执行逻辑。它关注入口、状态、数据与授权如何流动，不复制单个脚本的
实现细节。精确分支以当前源码和测试为准。

## 主任务生命周期

```mermaid
flowchart LR
    R[用户请求] --> IA[Instruction Analysis]
    IA --> DQ{工程证据后仍需用户决定?}
    DQ -->|否| RC[Risk Classification]
    DQ -->|是| DG[Decision Gate]
    DG -->|resolved| RC
    DG -->|第 11 次或仍阻断| FR
    RC --> AB[Authorization Boundary]
    AB --> SL[Scope Lock / read-only boundary]
    SL --> ED{Execution Decision}
    ED -->|普通任务| DE[Native Direct Execution]
    ED -->|显式复杂/恢复/loop| MA[Managed Admission]
    MA -->|control-only| CNO[成功 no-op / 零持久化]
    MA -->|blocked / route-not-ok| BFAIL[失败 / 零持久化]
    MA -->|contract-required / full-runtime| AUTH[V9 route + admission 内部回执]
    AUTH --> MW[Managed Workflow + 单快照]
    CNO --> FR
    BFAIL --> FR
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
| 核心步骤 | 解析目标、Acceptance 与 `out_of_scope` → 工程事实优先的关键决策 → 风险/授权判断 → Direct 或 Managed → 测试/Review/并发决策 |
| 默认分支 | 原生强 Agent Direct Execution |
| 可选分支 | workflow、bounded loop、`wuyong-task-resume`/takeover、真实独立 work units |
| 输出 | 执行范围、实际结果、验证证据、最终状态 |
| 失败边界 | 真实业务歧义、仓库外写入、凭据、生产、不可逆数据、付费服务、未授权 Git/发布 |

旧外部方法名称或直接 modifier 输入只做兼容归一化，不建立平行生命周期。route template
是内部执行投影，不是用户菜单。

置信度：`已验证`。证据：`E-WIZARD`、`scripts/wuyong_route_engine.py`。

### L01a：关键决策与用户交互

```text
检查代码/测试/配置/文档/历史/地图/知识/运行证据
  → 工程已有答案、用户已授权或存在明显安全占优方案：模型自动解决，0 次交互
  → 只有业务/目标/Acceptance/范围/不可逆或外部授权且必须由用户决定：
      宿主签发 task_interaction_id + wizard_invocation_id，绑定 repository identity
      → 固定 active index 找回同一任务唯一仓库外 Decision Session
      → 校验 facts/evidence insufficiency/user-only/impact/recommendation evidence
      → question/alternatives/recommendation 涉及创建或命名新分支、创建 PR：直接拒绝，不进入询问
      → dedupe_key 未解决复用；resolved 不重问
      → 第 1–10 次允许；第 11 次 blocked/user_interaction_limit_reached
      → 最终报告/取消后 closed|abandoned；过期为 expired，非 active 不再接收问题
```

`default_user_interactions=0`，`max_user_interactions_per_task=10`。该计数器不读取或修改
Managed Workflow `max_iterations`；普通任务不创建 Session，敏感原文不持久化。计数
不能通过漏传 Session ID、更换 `session_root` 或调用方整数重置；锁只有在持有 PID
不存在或明确过期时原子回收。只要需要创建、读取或解决 Session，就必须提供可信任务身份
和 canonical repository root，只有完全不接触 Session 的自动解决例外。

## L02：写任务 Scope Lock

```text
create-session
  → 捕获真实 HEAD、Git -z 状态、Dirty Patch 指纹
  → v2 绑定 goal / output / Acceptance / semantic in_scope / semantic out_of_scope /
     constraints / assumptions
  → 独立绑定 expected paths / recursive roots / no_touch / excluded paths / change budget
  → 首次产品写入前，可信 Decision receipt 可按 category 原子更新原 Session
  → 首次写入
  → 发生任务 Diff 后合同冻结，禁止重新解释目标或事后补授权
  → 若出现预期外路径：
       普通生产/非确定性支持文件 → authorize-expansion（必须已有用户授权）
       所有预期外路径 → authorize-path（必须发生在写入前）
  → 若用户接受任务前 Dirty File 的当前内容：
       authorize-dirty-waiver
       → 绑定 file + Acceptance + authorization reference + baseline/current fingerprint
       → baseline kind=ignored 且属于初始具体路径/递归根时，可精确补足未预列 dirty 授权
  → audit-diff
  → 比较 actual changed files、claimed files、scope map、Dirty 原子、waiver receipt 与预算
  → Verification Runtime 投影 live baseline ignored 分类
  → same-process capability 绑定分类、waiver、当前指纹与 Verification context 后二次审计
```

状态与失败语义：

| 状态/原因 | 含义 |
| --- | --- |
| `in_scope` | 路径、授权、Dirty、预算和 Change Scope Map 一致 |
| `scope_expansion_required` | 普通生产或非确定性支持文件需要 Material Expansion 授权 |
| `needs_user_decision` | Dirty File 无法证明原 Patch 保留或授权不完整 |
| `changed_file_claim_mismatch` | 调用者声明与真实 Git Diff 不一致 |
| `blocked` | no-touch、未授权写入、非法 reason/source 或其他不变量失败 |

`expected_write_roots` 递归授权并监控后代，但不能覆盖 `no_touch`；初始具体路径和递归根
后代不消耗 unexpected module budget。Dirty waiver receipt 只对绑定文件生效：
该文件自身 fingerprint 变化即失效；其他合法任务文件变化不使 receipt 失效，但仍进入
完整任务 Diff 与 Verification context。Verification 只接受同一进程 live Scope audit
产生的精确 receipt 投影，调用方预载或拼装 receipt 必须 fail closed。
Session baseline 为 `ignored` 的初始目标必须先保持 `unauthorized_preexisting_dirty_file`
阻断；只有内容绑定的用户回执才解除该行阻断。tracked/untracked、初始范围外和
`no_touch` 不共享此例外，ignored 文件也继续参与所有 Diff 与映射审计。
stateless `evaluate` 不信任 payload 自报的 ignored 分类；Verification Gate 仅把 live
Scope audit capability 绑定的分类传入可信参数。路径键按 Unicode NFC 比较，删除态以
`missing` 指纹进入同一回执协议。
上述任务合同字段进入 `scope_contract_sha256`。第一次写入后不得静默改变目标、
Acceptance 或非目标；用户批准扩围后只能以 CAS 更新既有 Session，不能新建 Session
绕过。Scope Lock 使用仓库外 canonical repository index 跨任意 `session_root` 维持
单一 active Session；扩围路径一旦登记，就永久要求匹配的 expansion receipt、
`authorized_scope_expansion` 来源和写前 `authorize-path`，不得因更新
`expected_write_paths` 降级为初始范围。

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

不加载 `wuyong-task-context`，不创建任务号、持久化 context/artifact、
`snapshot/current-context.md`、完整 Slice Contract、worktree 或例行 reviewer；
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
  → Workflow Admission（admission-before-artifact）
      → control-only：成功 no-op，零写并报告
      → blocked|route-not-ok：失败、零写并报告
      → contract-required|full-runtime 且 task_persistence_required=true：继续
  → 编译 active-slice runtime contract
  → 加载 internal wuyong-task-context
  → bridge 生成 checkpoint admission v1（checkpoint context 四参数 all-or-none）
  → checkpoint driver v3 从 canonical state path 安全重读并验证 state/admission
  → driver 自动物化 workflow checkpoint binding v1，绑定 workflow/run/slice/status/admission digest
  → 可选 --workflow-binding 仅作 exact 一致性审计
  → driver 复验 route/admission/binding/state
  → authorize_managed_checkpoint(...) 生成绑定全链且不可持久化的内部 receipt
  → save_snapshot(..., authorization=receipt) 复验 v4 全部 identity binding
  → 平台安全存储分派：POSIX dir_fd/flock；Windows verified-parent handles、reparse rejection 与 named mutex
  → exclusive create 首个 project-local v4 current snapshot
  → 后续 checkpoint 使用 revision + 完整 Markdown digest bound CAS 原子替换
  → 每次 resume/list/validate 重新打开 canonical workflow state 并复验文件与身份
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

`wuyong-task-resume` 是该链的只读公开恢复别名：它只从当前
`IMPLEMENTATION_ROOT/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md`
读取并校验 canonical 快照，然后把 payload 交回 Wizard preflight；它不直接保存、
迁移或修复快照，也不读取原生 Codex session。

该详细路径与本文件主生命周期使用同一套 Change Impact Review、地图同步和最终 Gate 语义。

唯一 current snapshot 路径为
`<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md`。
每个 `snapshot/` 成功保存后只保留这一份文件；raw evidence 不进入 Markdown context。
POSIX 通过 anchored `dir_fd`、`O_NONBLOCK|O_NOFOLLOW`、directory `flock` 与 inode
revalidation 固定路径；Windows 通过 `NtCreateFile` verified-parent 相对 handle、
reparse point 拒绝、拒绝 `FILE_SHARE_DELETE` 的祖先句柄、named mutex 与 handle-based
atomic rename 提供等价边界。两个 adapter 都在读取前后复验 regular-file 类型、目录项/
打开对象 identity 与 size/mtime/ctime。快照缺失、损坏、CAS 冲突、当前平台安全文件
原语缺失或 workspace drift 未解决时恢复 fail closed；不提供 check-then-open fallback。
`large-playdown` / `takeover` 等 route 名称不自动触发写入。

低层 direct save、CLI/JSON 传入 receipt、非工厂 receipt、non-managed snapshot 或
project/task/root/route/admission/slice/workflow/run/state 任一绑定不一致均不得写入。
Direct/control-only 不请求 authorization receipt，只走成功 no-op；blocked/route-not-ok
返回失败且零写。snapshot 新写 schema 为 v4；v3 仅 resume/list/validate，下一次写必须
用新的 v1 admission、driver 自动物化的 binding/v3 receipt 与 v3
revision/full-digest CAS 迁移为 v4。生产调用方不手工构造 binding；
`--workflow-binding` 仅在需要时提供 exact 一致性审计断言。

canonical workflow state 的项目相对路径为
`codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`。
每次 resume/list/validate 都以 `O_NONBLOCK|O_NOFOLLOW` anchored descriptor 重新打开
snapshot/state，读取前后校验 regular-file 类型、descriptor/path identity 与
size/mtime/ctime；state 另检查 16 MiB 上限并从本次 bytes 重算 SHA-256。state 顶层
workflow/run/slice 与 canonical path/bytes digest 同时进入
binding/admission/snapshot/receipt 校验，因此跨 namespace replay 或替换 fail closed。

domain-separated SHA-256 仅提供无密钥完整性关联，不是数字签名/HMAC，也不提供
nonce/freshness。它不能单独认证整体可改写输入的攻击者或拒绝同一 exact binding 的旧
packet；安全边界还依赖 canonical namespace、secure revalidation、进程内 receipt 与
CAS，外部真实性需要可信签名/attestation。
receipt 本身只是 fail-closed API discipline / accidental-misuse guard；它不是同进程
tamper-resistant security capability，任意 Python introspection / `object.__setattr__`
位于信任边界内。

完成态实行双重 authority。workflow runtime 必须为 `status=closed_done` /
`completion_decision=done`；snapshot 必须是 `status=completed|closed`，同时满足
`validation.status=pass`、`validation.completion_decision=completed`、
`validation.pending=[]`、`blockers=[]` 且 acceptance matrix 全部 `pass`，才能形成
完成终态；任一侧单独成立都不足够。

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
  → Review Bundle 固定真实 review target、task diff、文件 fingerprint 与 hunk hash
  → Task / Scope Compliance：逐项 Acceptance Verification binding、目标一致性、额外行为、
    同文件夹带修改、Changed File 映射、semantic out_of_scope 与独立路径审计
  → Global System Risk Review：调用/状态/数据/资源/保护/业务/运行影响
  → 两个方向独立结论；combined review 只有双向 PASS 才可 PASS
  → 合同/Acceptance/hunk 证据缺失为 INCONCLUSIVE；任一失败都不能被掩盖
  → 判断结构/逻辑/业务地图影响
  → 更新受影响地图
  → 无正文影响时记录理由
  → 追加 docs/project-map/CHANGELOG.md
  → 最终 Scope Audit 和 Verification Gate
  → 若已授权则执行发布
  → Final Reporting 汇总真实结果
```

v2 `out_of_scope` 是业务语义，路径越界只由 Scope Guard 的路径字段和实际 Diff 决定；
v1 才只读兼容旧 path/glob。`pass/met` Acceptance 缺少同一 Scope Session、当前
task diff、Verification context、command/evidence mapping，或 semantic hunk 缺真实
Diff fingerprint/content hash 时不得 PASS。`combined_review` 保留 global/task 两侧状态并使用
`union_without_suppression`：任一侧失败为 `fail`，缺少另一侧为
`not_evaluated`，只有双侧 PASS 才能合并 PASS。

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

默认不创建分支、不 commit、不 push；本仓维护提交必须位于 `main`，除非用户当前指令显式
要求创建或使用其他分支。新分支创建授权不能由 commit、push、publish、Worktree、隔离、
并发或工具建议推导；缺少显式指令时继续当前分支，无法继续则 `blocked`，Decision Gate
和任何用户可见问题均不得询问、暗示、建议或咨询创建、命名新分支。Policy Enforcer 只
接受宿主从当前显式指令派生的 `branch-creation-authorized`，否则硬阻断且不返回
`needs_user_decision`。创建 PR 与 force push 永久禁止；Route Engine 和 Policy
Enforcer 对 PR 创建请求直接 `block`，读取或审查既有 PR 不受此创建禁令影响。任务前
无关 Dirty File 不得进入 package。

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

## L12：项目级初始化、刷新与检查

```text
用户明确请求项目级 Agent 开发体系初始化/刷新/检查
  → Wizard 归一化 route=project-init
  → 加载 internal wuyong-task-init
  → 选择 initialize | refresh | validate
      → initialize：检测 existing/greenfield project，规划五个项目级配置
      → refresh：根据 freshness/目标刷新项目画像、命令、验证或领域资料
      → validate：只读检查结构、引用、新鲜度、scope policy、命令、验证和 Agent 说明
  → 需要代码地图时组合 wuyong-code-map 的 scan-plan/可信度合同
  → 需要业务知识时组合 wuyong-business-map 的 source/claim/ontology/graph/gap 合同
  → 每类写入分别通过 Scope Lock 与对应授权
  → Verification Gate 绑定实际命令、退出码和 Diff
```

五个基础产物为 `project.agent-profile.json`、`project.scope-policy.yaml`、
`project.verification-profile.yaml`、`project.command-catalog.yaml` 和
`project.init-manifest.json`。`plan`、`freshness` 和 `validate` 保持只读；
`initialize` / `refresh` 只有在当前请求、目标项目路径、Scope Session 和对应
`write-authorized` 条件同时成立时才写入。

项目画像可引用现有统一术语和重要决策记录。有效 Business Map 使用
`role=projection/authoritySource=business_map`；已有用户维护 glossary、
`domain-glossary.md`、`CONTEXT.md` 或领域说明时使用
`role=authoritative_input/authoritySource=user_maintained_domain_doc`；静态候选只能是
proposal/unverified，无来源为 `none/not_found`。新画像不同时输出 legacy
`projectionOnly/sourceOfTruth`，旧画像可读并在刷新时迁移。模块只索引已有完整 Decision
Record，不完整记录为 `review_required`；
三条件只控制“建议创建”，模块本身不创建 ADR。五个基础产物数量不变，相关引用和状态
进入 freshness。

`refresh --target` 只重写被选中的产物并保留其余 ownership/集成状态；严格校验同时检查
schema 嵌套类型、manifest ownership、受管理内容摘要和 freshness。Code Map 的空 graph
或仅有状态字段不能提升为 ready；Business Map 必须使用权威 validator，source/claim/node
计数和 review-required gap 会使结果保持 `partial`。Business Map 初始化直接读取其权威
target-KB 模板和 source 枚举，缺少 PyYAML 时只对该受限模板使用确定性标准库解析，不复制
通用 YAML 或第二套业务知识合同。`AGENTS.md` 只绑定受管理段摘要，用户在标记外的内容可
独立维护。所有项目输入在读取、摘要或交给 provider 之前逐组件拒绝 symlink 并复核 resolved
boundary；Business Map root 不能与源码、测试、构建、生成、敏感或 no-touch/unreadable
路径重叠。Provider 子进程使用不在 provider 源码树写 bytecode 的受限环境。CLI 对 policy
block、stale/partial、schema/参数错误分别返回稳定 JSON 和退出码。

项目目录、`.code-map/**`、业务知识根和 `AGENTS.md` 受管理区域的授权互不推导；
`project-root` 也不能扩大为父目录授权。项目画像、scope policy、代码地图、业务知识候选
或 stale 建议都不授予当前或未来任务写权限。该链不修改产品源码，不自动安装依赖、
`git init`、创建分支、commit、push、PR 或发布；单独 code-map/business-map 请求仍进入
各自领域能力，不加载 `project-init`。

置信度：`已验证`（合同、实现和端到端回归）。证据：`E-WIZARD`、
`E-MODULE-REGISTRY`、`E-PROJECT-INIT`、`E-CODE-MAP`、`E-BUSINESS-MAP`、`E-TEST`。

## 核心状态与对象

| 对象 | 产生者 | 消费者 | 权威边界 |
| --- | --- | --- | --- |
| Scope Session | `scope_guard.py create-session` | authorize/audit/Verification | 临时、仓库外；绑定真实 Git 基线、递归根、内容绑定 Dirty waiver receipt |
| Decision Session | 宿主可信任务身份 + Decision Gate 首次真实问题 | Wizard、可选 Managed snapshot 摘要 | Direct 仓库外；唯一 active index、10 次任务预算、closed/expired/abandoned 生命周期，只存脱敏 hash |
| Slice/Work Unit | Workflow Runtime | Runtime Foundation、Verification | 只在 Managed Workflow；不等于完成 |
| Evidence | 测试、日志、trace、静态扫描 | Verification/Review | raw 进 ARTIFACT_ROOT，summary/context 只存链接 |
| Verification Decision | Verification Gate | Final Reporting、Publish Gate | 唯一完成依据 |
| Skill Registry | `wuyong-skill-versions.md` | 安装、校验、索引生成 | 可发现 Skill 版本权威 |
| Module Registry | `internal-modules/registry.json` | loader、能力索引 | 内部 Module 清单权威 |
| CodexMgr metadata | CodexMgr backend | 本地 UI/CLI | 观察和队列 metadata，不授予执行权 |
| Project Init Profile / Manifest | internal `wuyong-task-init` | 后续 Wizard 调查、freshness/validate | 项目级证据和建议；不授予写权限，不替代实时 Scope Lock |
| 工程地图 | 当前源码/registry 的人工维护投影 | AI/维护者 | 导航与影响审查，不替代事实源 |

## 逻辑更新触发器

发生以下任一变化时必须更新本文件：

- Wizard 六职责、Direct/Managed 分流或 route normalization 改变；
- Scope Lock、Policy、Git Dirty、Material Expansion 或 no-touch 语义改变；
- 关键问题判定、用户交互计数或 Decision Session 语义改变；
- Workflow 状态、恢复上限、work unit、delegation 或 Runtime Foundation 合同改变；
- Verification、Review、完成状态或 publish gate 改变；
- Skill 注册、安装、生成索引或外部能力治理流程改变；
- project-init 的 initialize/refresh/validate、领域组合、项目产物或授权边界改变；
- CodexMgr 的执行/安全边界或持久化逻辑改变；
- 新增跨组件状态流、数据流或失败语义。
