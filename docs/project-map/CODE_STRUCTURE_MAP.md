# 代码结构地图

本地图只投影当前稳定拓扑。精确名称、版本、route 和文件清单分别以公开版本 Registry、
内部 Module Registry、capability metadata、源码和测试为准。

## 总体结构

```mermaid
flowchart TD
    U[用户 / Agent] --> W[wuyong-task-wizard]
    U -. 只读恢复别名 .-> R[wuyong-task-resume]
    R --> W
    W --> D[Native Direct Execution]
    W --> M[Optional Managed Workflow]
    D --> S[internal-runtime/scope-lock]
    D --> V[Verification Gate]
    M --> WR[wuyong-workflow-runtime]
    WR --> TC[Task Context]
    WR --> AP[Artifact Provenance]
    WR --> PKG[unregistered internal-runtime packages]
    W --> P[Policy Enforcer]
    W --> CM[wuyong-code-map]
    W --> BM[wuyong-business-map]
    BM --> BK[wuyong-business-knowledge]
    W --> CA[Chrome Access]
    W -. diagram intent only .-> DA[Diagram activation bridge]
    DA --> IREG
    IREG --> DD[Diagram Capability / Facade / Adapter]
    DD --> AC[Archify public CLI contract]
    AC --> AE[Archify independent external engine]
    AE --> DO[transactional HTML + same-stem JSON receipt + public SVG/PNG export + visual-check sidecars]
    W --> TI[Task Init]
    W --> SM[Skill Maintenance]
    PUB[wuyong-skill-versions.md] --> W
    PUB --> R
    PUB --> CM
    PUB --> BM
    PUB --> BK
    PUB --> WR
    IREG[internal-modules/registry.json] --> TC
    IREG --> AP
    IREG --> P
    CAP[component capability metadata] --> GEN[generated registry projections]
```

## 顶层区域

| 区域 | 当前职责 | 权威性 |
| --- | --- | --- |
| `README.md`、`AGENTS.md` | AI 导航、仓库级规则和唯一入口 | 现行规范 |
| 根级 `wuyong-*/` | 6 个 discoverable Skill 源码 | Skill 实现源 |
| `wuyong-task-wizard/` | 六职责入口、归一化和内部能力宿主 | Wizard 合同源 |
| `wuyong-task-wizard/internal-modules/` | 8 个按窄 route lazy-load 的内部 Module | Module 实现源 |
| `wuyong-task-wizard/internal-runtime/` | Scope drift、Graph IR、Decision Graph、test evidence、foundation、execution adapter、verification 等确定性 package | 非路由代码包；旧 Decision Session / Decision Gate 仍已删除，新 Decision Graph 不是生命周期 |
| `scripts/` | Registry/metadata 生成、Context/Invocation/Prompt governance、安装辅助、验证编排、Direct activation 的纯内存 telemetry/A-B 分析，以及 no-touch CodexMgr 所需的 compatibility script | 自动化实现与非路由兼容边界；governance candidate 不自动改写 instruction |
| `test/`、`selftests/` | 合同、fixture、平台和端到端回归 | 测试事实源 |
| `registry/`、`schemas/` | capability schema、Context Cost baseline、Context Pointer、Vocabulary 与生成投影 | authored governance + 派生索引；版本仍归版本 Registry |
| `install.*`、`platform/` | 安装 Registry 中的 public/installable Skill | 安装实现；不按 model discovery 过滤 user-only entry |
| `docs/project-map/` | 当前结构、逻辑、业务投影及变更账本 | 人工同步视图 |
| `codex_context/`、`codex_artifact/` | admitted Managed Workflow 的 context/artifact | 运行产物，不是源码事实源 |
| `external-projects/`、`upstream-audits/` | 外部项目安装/集成资料与历史审计；Archify 仍位于独立代码库 | 参考与集成边界，不是 vendored source |

`prompt-packs/` 与无调用方的 `templates/agent-friendly-project/` 已删除。普通任务不再通过
prompt pack、profile、通用项目脚手架或角色模板加载方法论。旧 `templates/shared-memory/`
HOT/WARM/COLD 上下文池也已删除；Task Context 不维护第二套 context index 或自动加载生命周期。

## Public/installable Skills（6）

| Skill | 版本 | 结构角色 |
| --- | --- | --- |
| `wuyong-task-wizard` | 4.15.0 | 唯一公开任务生命周期入口；thin contract + conditional references + diagram activation bridge |
| `wuyong-task-resume` | 0.5 | user-only project-local canonical snapshot 只读恢复别名 |
| `wuyong-code-map` | 1.4.1 | 可复算代码图谱、前端源码拓扑、统一 Graph IR adapter 和影响查询 |
| `wuyong-business-map` | 1.2 | Candidate v2 prospective admission、terminal transaction、BUILD/MAINTAIN/PROMOTE/PROJECT、per-entity coverage/freshness/pages 与 lightweight CONTEXT |
| `wuyong-business-knowledge` | 1.2.3 | 只读消费 Business Map，研究 proposal 通过 Candidate Pack v2 回流 admission |
| `wuyong-workflow-runtime` | 3.6.0 | admission 后的持久化、恢复、并发与有界恢复 |

Invocation 三轴由 capability metadata 管理；public/installable 不等同于 model discoverable。版本事实源是 `wuyong-skill-versions.md`，其次是各 Skill 的 `VERSION`。

## Registered Internal Modules（8）

| Module | 当前边界 |
| --- | --- |
| `wuyong-chrome-access` | 登录态浏览器与 credential-sensitive host adapter |
| `wuyong-diagram-designer` | 0.4；diagram intent/type routing、请求/结果适配、Archify 探测与公开 CLI invocation、receipt normalization、验证/产物集成，以及显式 legacy compatibility |
| `wuyong-policy-enforcer` | 普通本地可逆动作默认 allow；真实生产/凭据/费用/不可逆/仓库外边界的确定性三态判定 |
| `wuyong-verification-gate` | real command/oracle/final Git diff/risk-related mapping/review completion evidence；不依赖 opaque Host capability 才能 PASS |
| `wuyong-task-context` | 0.22；project-local snapshot、CAS、lease、resume 与平台安全存储 |
| `wuyong-task-init` | 用户显式项目 initialize/refresh/validate |
| `wuyong-artifact-provenance` | canonical roots、安全相对路径、anchored read、manifest/claim/source digest 闭包与 proposal |
| `wuyong-skill-maintenance` | Registry/capability/version 与外置 Git relation |

精确 route、facade activation 与依赖以 `wuyong-task-wizard/internal-modules/registry.json` 为准。
Wizard 安装包内的确定性 route engine 产生 `optional_modules`，activation bridge 只在 diagram 命中后
从 registry 解析 facade。普通非 diagram Direct route 加载 0 个 Module、执行 0 次 Archify probe；
纯 library、schema、validator 与 adapter 不注册为 Module。

`wuyong-diagram-designer` 是 diagram intent 命中后才加载的内部 Capability / Facade / Adapter，
不是第二个 Diagram Engine。它通过显式 executable、环境配置、已配置安装或 `PATH` 发现 Archify，
只以 argv list 调用 Archify 的公开 CLI 并归一化 receipt、diagnostics 与 artifact identity；正式实现
不硬编码开发机路径、不 import Archify 内部模块，也不复制其 schema、layout、routing、renderer、
viewer 或 diagram-specific validator。Typed IR、diagram validation、layout/routing、rendering、viewer、
export、visual-check 与 architecture delta 均由独立 Archify 项目拥有；Archify 2.16.0 提供公开
headless `export` CLI，并将 `deliver` 的 HTML 与同 stem JSON receipt 作为事务交付对。旧 `DiagramSpec`
与本仓 renderer 只保留为显式 compatibility/fallback，不与 Archify 竞争主引擎所有权。

## Unregistered Deterministic Packages

```text
wuyong-task-wizard/internal-runtime/
  scope-lock/
  graph-ir/
  decision-graph/
  test-evidence/
  foundation/
  execution-adapter/
  verification/
```

`graph-ir/` 是 Code Map 与 Business Map 共用、并由 Business Knowledge 直接复用的未注册内部 library：
`unified_graph_ir.py` 是唯一实现，`unified-graph-ir-v1.schema.json` 固定机器合同。两个 Map 的
domain adapter 通过 path-anchored loader 消费它；该目录不是 public Skill、Module 或 route，也没有
手工维护的 deployed mirror。Evidence 分离跨 revision 稳定的 source identity 与具体 observation
identity；GraphChangeSet 可显式 `add_evidence`，并要求 node 删除同时声明 incident edge 删除。

`decision-graph/` 是 Graph IR 的 task-domain adapter（任务领域适配器）：`decision_graph.py` 拥有不可变工程 Decision
记录、固定关系语义、完整性校验、双向因果查询、先例候选、影响分析和可重建投影，但不注册为
Skill 或 Module。节点只保存各 canonical owner 的规范引用；Action 与 Outcome 在 v1 不建立独立
节点，前者没有现成稳定 `action_id`，后者仍由 WorkUnit result 与 Verification 结果拥有；先例结果只
聚合计划选择、规范引用与原样验证结果。`managed_integration.py` 是 Wizard/host 的 post-commit
组合 adapter：canonical owner 先提交并释放锁，它再派生 workflow/run 作用域身份、验证引用闭包并
批量写图；Runtime 不反向导入它。字段级合同、
CLI、经过实际渲染检查的架构图和边界说明见
[`internal-runtime/decision-graph/README.md`](../../wuyong-task-wizard/internal-runtime/decision-graph/README.md)。

Business Map 的 knowledge hardening 继续位于 `wuyong-business-map/` 内部 deterministic implementation：
Candidate Pack v2 是新 admission 合同，v1 仅作为历史读取或确定性 normalization 输入；Pack 先形成 prospective staging snapshot，经既有 Source/Claim/Ontology/Identity/Graph/Gap/
Conflict/Page/Lifecycle validator 后，才由 `admission/transactions/<pack-id>/transaction.json` 记录 owned
file set、before/after digest 与 publish progress 并发布 canonical state。`committed` 是不可重放写入的终态，
staging 可清理；`admission/.writer-lock` 以本机进程证据保护 PROMOTE/MAINTAIN/PROJECT 写入。该目录不是 Workflow Runtime、
public Skill、Internal Module、数据库或第二知识库；最终 Knowledge Page、Coverage 与 CONTEXT 都是从
committed canonical snapshot 重建的 projection。公开 Skill 保持 6 个，Registered Internal Module 保持
8 个。

`foundation/` 1.3 是原 Runtime Foundation 确定性代码的内部 package，不再是可路由 Module。
`scope-lock/{scope_guard.py,git_scope.py}` 是 Scope 的 canonical owner；`foundation/assets/runtime/`
中的同名文件是逐字部署镜像，由 `scripts/sync_scope_guard_runtime.py --check` 校验 SHA parity。
它记录任务开始时的真实 Git workspace baseline，并在最终从 actual diff 检查 repository boundary、
`no_touch` 和 unrelated change；不提供 path/expansion/Dirty waiver 的写前审批 API。
Scope hot path 以 request-local `WorkspaceObservation` 批量采集 Git 事实；后续分类和 Verification
reclassification 复用同一 observation。current v5 Session 使用无 legacy migration 的 fast load，
active write 只查询 repository identity 对应的 live index。profile hook 默认关闭，仅测试时记录
Git subprocess、扫描、SHA 和阶段耗时。
`execution-adapter/` 只保留白名单、无 shell 拼接、timeout、截断标记、artifact 捕获、process
identity、unknown outcome 与 redaction。它们不得出现在用户菜单或 ordinary direct route。
`scripts/habit_agent_cleanup_gate.py` 不注册、不路由，只导出 no-touch CodexMgr 已证明消费的
`STATUS_VALUES` 四值 persisted completion-safety vocabulary；旧 Habit evaluator、CLI、Skill
与 dedicated selftest 不随之恢复。

根 Skill capability 的唯一 canonical 文件是 `skill.capability.json`；同步器在该文件上维护
hybrid manual/generated 投影。无生成器、无生产消费者的 Workflow `skill.capability.json.source`
sidecar 已删除，相关测试只读取 canonical JSON。SafeNet 所需的脚本 `.source` 不受此规则影响。
`scripts/run_all_checks.py.source` 是人工维护的编排事实源，`scripts/run_all_checks.py` 是 SafeNet
受保护的内部可执行镜像；仓库内没有二者之间的合法物化器。Linux、macOS 与普通 POSIX 的正式
入口是 `python3 scripts/run_all_checks.py.source ...`；Windows SafeNet 的正式入口是
`py -3 scripts/run_all_checks_protected.py ...`。Windows 命令行（CLI）通过固定启动器
`run_all_checks_effective_protected.py` 加载镜像，`protected_healthcheck_plan.py` 以 sidecar 内固定的
规范化换行后的 UTF-8 整文件 SHA-256 绑定权威源码并在读取前后复核，同时以抽象语法树（AST）
只读解析源码内唯一的静态投影 literal；受保护基础计划和生效计划摘要只从该 source-owned literal
取得并校验，必要时
补入唯一的
`decision-graph-selftest`。该组合不执行 `.source`、不复制完整检查列表、不提供写入式同步；镜像
已经包含规范完全一致的 DG 检查时不再补入（no-op），原 `run_all_checks.py` 仍独占受保护路径的
执行和结果摘要，但不是独立用户入口。
`scripts/healthcheck_canonical_entry.py` 与 `run_healthcheck_canonical_entry_selftest.py` 只验证固定的
入口文档、CI、行为测试和兼容调用声明，不保存 quick/full 检查列表；
`audit_skill_cluster --include-all-checks` 复用 `run_all_checks_effective_protected.py` 的加载器。
Workflow Runtime 的 canonical runner 是 `workflow_orchestrator.py`，bounded state machine 是
`autonomous_loop.py`；旧 `autonomous_dispatcher.py` 第二 CLI 无生产调用方且不在 capability 的
supported command/required-file 合同中，已与其 stale test 一并移除。
`verification/` 与 `test-evidence/` 是 `wuyong-verification-gate` 调用的确定性执行 package，
不注册、不独立路由，也不形成第二个 completion authority。旧 command guard facade 已删除，
命令、Git 与 publish 风险统一由 `wuyong-policy-enforcer` 的 canonical engine 判定。
Verification Gate 的 canonical core 只有一份；`verification_gate_runtime.py` 是 path-anchored thin
loader，不再维护第三份 661 LOC 逻辑镜像。`run_all_checks` 把 check 组织为 leaf DAG，并用
`cpu|git_repo|scope_repository_index|process_registry|browser|filesystem_global` resource class 表达
真实冲突；同一 suite 进程内，每个非 CPU class 使用进程全局锁，同 class 全部串行，CPU 可共享。
外部并行 suite 不受该锁协调。Quick 只跑 Tier-1 smoke，完整 Runtime fixture 留在 Full。新增 performance/complexity
guards 约束稳定操作次数和退役架构回归；wall clock 只作诊断。

## 依赖方向

```text
用户目标
  -> Wizard
    -> Direct: workspace baseline -> native execution -> final scope drift audit -> Verification Gate
    -> Managed: admission -> Workflow Runtime
       -> Task Context / Artifact Provenance / internal runtime packages
    -> explicit/high-risk: Policy / Chrome / Init / Maintenance
    -> diagram intent: Diagram Capability -> Archify public CLI -> independent Diagram Engine
    -> domain intent: Code Map / Business Map / Business Knowledge

Business Map -> deterministic lightweight `projections/CONTEXT.md` language pack
Business Map -> Business Knowledge（只读依赖） -> Review Pack / static HTML projection

wuyong-skill-versions.md -> discoverable Skill / VERSION -> installer
internal-modules/registry.json -> lazy internal modules
component capability -> generated registry projection
source + contracts -> tests/selftests -> verification
```

不可倒置：生成 Registry 不覆盖版本事实源；internal Module 不成为公开入口；snapshot、worker
result、cache、地图和运行 artifact 不拥有完成权限；运行产物不成为源码或长期知识的默认事实源；
Archify engine evidence 不取得 mouse-skill task completion authority。

## Runtime 与平台结构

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

POSIX adapter 使用 anchored descriptors/flock/inode revalidation；Windows adapter 使用
verified-parent handles、reparse rejection、named mutex 与 handle-based replace。控制文件由
Task Context 的 `secure_control_file.py` 安全读写；新增的有根目录约束原子写接口复用同一
Windows handle/POSIX `dir_fd` 机制。raw evidence 只进入 `codex_artifact`，
Markdown context 只保存摘要、manifest、handoff 与 links。Artifact Provenance 从同一 anchored
read 绑定 path/size/object/ancestor identity 与 SHA-256；claim 只能通过 `evidence_refs` 闭包引用
manifest，knowledge proposal 的 `source_links` 也绑定 manifest digest。真实 bytes 的 secret 扫描
不能被调用方自报 redaction 绕过；仓库当前没有 restricted-evidence platform adapter，因此该级别
固定 fail closed。

## 更新触发器

以下变化必须同步本文件：目录或组件增删移动、公开/内部发现边界变化、Registry/安装/生成
依赖变化、runtime package 所有权变化、平台存储路径变化、测试层或事实源变化。
