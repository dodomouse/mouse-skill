# 代码逻辑地图

本地图描述当前稳定的执行、授权、持久化和验证流。字段级合同以对应 schema、脚本与测试为准。

## 主生命周期

```mermaid
flowchart LR
    R[用户请求] --> I[Instruction Analysis]
    I --> K[Risk Classification]
    K --> A[Authorization Boundary]
    A --> S[Record Git workspace baseline]
    S --> D{Managed runtime needed?}
    D -->|no| N[Native Direct Execution]
    N --> T[Single agent or temporary host delegation]
    D -->|yes| M[Workflow Admission]
    M -->|control-only| Z[zero-persistence no-op]
    M -->|blocked| B[blocked + zero write]
    M -->|admitted| W[Workflow Runtime]
    W --> C[Task Context]
    W --> P[Artifact Provenance]
    T --> V[Verification Gate]
    W --> V
    Z --> F[Final Reporting]
    B --> F
    V --> F
```

Wizard 只承担 Instruction Analysis、Risk Classification、Authorization Boundary、Optional
Runtime Admission、Verification Gate、Final Reporting。模型原生完成普通理解、计划、实现、
调试和轻量自检。

## Direct Execution

Instruction Analysis 的方案讨论采用 evidence-over-agreement：用户判断只作为待验证 claim；Agent 必须报告 material counterevidence、反例、成本与更优替代方案。允许有证据地同意，但禁止谄媚、迎合式同意和无证据赞美；挑战前提不改变用户目标或授权边界。

默认路径：

```text
理解目标 -> 记录 workspace baseline -> 原生执行必要的项目内修改 -> 最终 Diff 分类 -> 真实验证 -> 简短报告
```

不创建 task id、`codex_context`、`codex_artifact`、runtime ledger、worktree 或完整计划；不加载
Workflow Runtime、Task Context、Habit、Correction 或 Knowledge Module。普通 direct route
的启动 references、runtime modules 和 runtime artifacts 均为 0。Scope 只在开始记录 baseline、
在结束审计 actual diff；它不侵入普通编码循环。验证按变更风险选择 targeted 或 full。
Diagram Capability 不是普通 route 的启动依赖；只有明确 diagram intent 命中时才按需加载和探测
外部 engine。

Direct 可以使用宿主原生 temporary subagents，但不因此进入 Managed Workflow。每次 Wizard 激活
都必须启用 multi-agent，并采用 `opportunistic-safe-fanout`；Route 不把关键词作为并行资格事实源，也
不推断完整工作 DAG。初始 Scope 建立后立即执行 early fan-out checkpoint；强模型主动物化并启动至少
一个安全 helper，把 implementation/dependency/test/map 调查或最小只读复核分片并行；trivial 与纯串行实现也使用最小只读 helper，Map 不可用
时回退 live search。parallel policy 与宿主 `available|unavailable|unknown` capability 分开；Route 在
没有显式 compatibility override 时自动尝试已安装的 native Host 只读 probe，该 probe 不构造 authority、
不加载 Adapter/DB、不持久化，且未观察到 binding 时保持 unknown。available 且发现至少一个有意义的
safe-overlap opportunity 时继续按现有逻辑增加 temporary delegation；unknown 必须尝试一次轻量 spawn，unavailable
显式回退单 Agent。`spawn_overhead_not_worth_it` 不再能取消 Wizard 的首个 mandatory helper。
blocking readonly helper 也先请求，Main 继续不依赖该结果的工作；只有 capacity 内已 requested 且 Host 已观察到的 helper 才在真实 consumer edge 成为 wait target，未请求、unavailable 或 spawn failure 不制造等待，且不设置全局 barrier；
首轮新 surface 与 verification 阶段可再次 fan-out。分离写路径和无资源冲突验证可并行；共享写
路径或精确 `resource_conflict_writer_ids` 仅串行相关 writer，readonly helper 与不冲突 writer 继续；unknown、readonly 或重复 resource-conflict ID fail closed。结果定义所必需的依赖及冲突资源串行。主 Agent 只做一次
repo inventory/相关子图查询并分片 context，worker 输出保持紧凑，最终仍只有一个 canonical Git
observation、FinalScopeAudit 和 Verification Gate。Direct telemetry 只在当前任务内存中记录 ephemeral
parallel-opportunity decision、spawn request、Host observation/fallback reason，并聚合 assignment 起止、overlap 和
discovery/git 操作计数；request 与 observation 分离，caller interval 仅为 contract observation，只有既有
native Host evidence 能验证 activation。worker discovery observation 可关联 assignment 和 runtime/spawn
identity。该 telemetry 不调度、不持久化；overlap 只作为 concurrency metric，不冒充真实 Codex A/B speedup。
整个 Wizard task tree 同时最多 5 个 agents，Main 占 1 个，Direct helper、Managed worker、verification
helper 与 nested spawn 共用剩余 4 个 slots。Route/activation 每次请求都扣除 Host-observed live total；
Workflow Runtime 在 CAS 锁内把 `ready|dispatched|reattached|partial|unknown_outcome|stale` 计作 reservation，
最多补足 4 个 workers。Host 在真实 spawn 前仍需原子执行 task-tree 总上限，单批 clamp 不能替代该检查。

Final Reporting 在 Implementation、Verification、Knowledge Accumulation、Final Scope Audit 以及已授权的
commit/push 全部结束后才读取 Host OS local clock。所有最终状态与 readonly 任务都以
`系统时间：YYYY-MM-DD HH:MM:SS ±HH:MM` 作为用户可见最后一行；读取失败如实输出 `unavailable`，
不改变产品任务 Verification 状态，且该行之后不得再输出内容。

## Diagram Capability 与 Archify Engine

公开 `$wuyong-task-wizard` 接收用户任务后，只有明确 diagram intent 命中才 lazy-load
`wuyong-diagram-designer`。稳定执行边界是：

```text
public SKILL instruction
  -> deterministic diagram intent route
  -> route.optional_modules
  -> internal module registry activation contract
  -> DiagramRequest + facade invocation
  -> normalize type/source/output/policy
  -> resolve and probe configured Archify installation
  -> invoke Archify public CLI
  -> normalize receipt/diagnostics/artifact identity into DiagramResult
  -> Verification Gate evaluates task-level acceptance and truth
```

activation bridge 从 registry 解析 facade 路径和 request/result schema，不在公开 SKILL 或第二处硬编码
Archify 合同。否定绘图、普通 bugfix 与普通代码分析在 route 阶段返回，不读取 diagram integration
reference、不启动 facade，也不执行 `--help`、`doctor` 或任何 Archify process。

Adapter 从显式 executable、`ARCHIFY_BIN`、configured install/`ARCHIFY_ROOT` 或 `PATH` 解析 launcher，
以公开 help/doctor 能力和独立安装的 package metadata 检查 availability、version、command 与 diagram
type capability。探测只在 diagram route 激活后发生；它不读取 Archify renderer、schema 或其他内部
实现，也不把 Archify 的 receipt 字段合同复制为 mouse-skill 的第二 schema。

调用只经过 Archify 的公开 `validate`、`deliver`、`export`、`visual-check` 和 `compare` CLI contract，并以
argv list 捕获 exit code、bounded stdout/stderr、strict JSON receipt、diagnostics 与 artifact digest。
标准交付事务为 `validate` → `deliver` → 按请求 `export` → 按 policy `visual-check`：`deliver` 的 HTML
与同 stem JSON receipt 必须相邻且同时存在，sidecar bytes 必须精确等于 stdout bytes，并绑定当前
Typed Source、HTML 的 path/bytes/SHA-256；public `export` receipt 继续绑定未变的 HTML 与隔离 SVG/PNG。
adapter 还从 Typed Source 复算 node/edge semantic fingerprint，并在后续阶段前复验 source、HTML、
receipt 的文件 identity，阻断交付后的替换或 TOCTOU 漂移。

外部命令由统一有界 runner 增量采集 stdout/stderr；非 UTF-8、非严格 RFC JSON、字节超限或 timeout
均 fail closed，超限与 timeout 会终止完整 task-owned process tree，而不是只结束直接 CLI 进程。
missing executable、unsupported version/capability、non-zero exit、timeout、invalid receipt、digest
mismatch、validation/delivery/export/visual-check failure 均 fail closed。Legacy fallback 只允许在 invocation
开始前确认 type 不支持、engine 不可用或 version/capability 不满足，并且请求显式允许且 legacy
backend 确实覆盖所需能力；Archify 已执行后的失败不得通过 fallback 掩盖。

Archify PASS 是 diagram engine evidence，只证明 artifact 通过对应 engine 检查；图中的业务/代码事实、
任务范围、required artifact 与整体完成状态仍由 mouse-skill Verification Gate 判定。Direct Execution
只在当前任务内把 receipt 与 digest 作为 ephemeral command/artifact evidence，不因此创建
`codex_context`、`codex_artifact` 或 provenance ledger；admitted Managed Workflow 才可由现有 Workflow
Runtime 和 Artifact Provenance 持久化 artifact manifest/evidence link。本 Capability 只返回归一化结果，
不拥有 task state、manifest schema 或 PASS 权限。

## Scope drift detector

当前 semantics v4 在 Session 创建时固化 `Task Scope Kernel`：primary goal/output、用户 Acceptance、
non-goals、用户约束和 explicit no-touch 共同参与 kernel digest，普通 `update-session` 不能改写。
Agent 只能追加有来源的 derived acceptance 和更新 advisory execution hints。`required_support` 必须有
可验证的 live source、compiler/test/runtime、schema/generated dependency 或 fresh graph-edge evidence；
自由文本 rationale 不能升级无关文件。图谱缺失、陈旧或未验证时回退 live code/test/runtime 调查，
不会阻断普通任务。Acceptance 与验证完成且无 Scope/current-goal blocker 后，Session 给出 completion
stop 并关闭；后续发现只进入 follow-up findings，不继续 side quest，也不新增用户确认。
`code_reference` 只在声明的 exact line/span 内验证 relation 与 file/symbol target；Python 的
calls/imports 优先用 AST 节点及行界证明，其他语言使用有界、relation-specific 文本证据，不再全文搜索。
Verification/Acceptance 缺失时 action=verify 且先停止继续写；明确失败时 action=
fix_from_verification_evidence，允许在同一 Kernel 和真实失败证据内修复后重验。

首次写入前，从真实 Git `-z` 状态建立 task-local Scope Session，记录 branch/HEAD、任务前
staged/unstaged/untracked/ignored 状态、preexisting dirty file states、初始 expected hints、
repository root 与 `no_touch`。任务开始时的整个工作树就是 authoritative workspace；Dirty
本身没有阻断权，连续修改同一 Dirty File 不需要 waiver。

一次完整 `WorkspaceObservation` 批量采集同一一致性时间点的 Git 事实和 request-local FileState；
分类、mapping、no-touch 与 FinalScopeAudit 纯消费该对象。Direct write 路径在 create 与 final 各采集
一次；Verification 在命令前后（以及 generated mutation 的 stability 点）仍采集不同一致性时点，
但同一 diff 的 reclassification 不重新 observation。Clean tracked tree 以 Git HEAD 为
baseline，不在 task start 全量内容 SHA；ignored 枚举先排除 build/cache/coverage/tmp、
`codex_context`/`codex_artifact` 等 volatile roots，但显式 no-touch ignored root 仍 fingerprint。

执行期间 expected paths、acceptance、supporting changes、verification plan 与 assumptions 可按
真实代码事实更新；同一仓库允许多个独立 Session。Direct Session 通过 Scope Drift Runtime 的
repository-scoped active-write lease 只序列化真正重叠的写路径；它不是 Workflow ownership、路径
ACL 或用户授权。已删除 Dirty waiver、逐文件/扩围授权 API、Material Expansion 人工 gate、change
budget hard block、写后 contract freeze 和 Decision receipt 绑定。

最终审计以 Git actual diff 为唯一 Changed File 事实源，自动生成
`requested_change|required_support|test_or_verification_support|generated_or_tool_output|unrelated_change`
分类。caller claim、初始 expected count/root 与预先 Acceptance mapping 只作诊断；只有 repository
escape、明确 `no_touch`、用户 readonly/freeze 或无法解释的 unrelated change 阻断。same-branch
commit/HEAD/workspace drift 优先自动 reconciliation。Scope 仍是独立确定性实现，但不再回答
“这个文件现在允许不允许写”。force push 由 Policy 永久阻断。

`phase=final` 只有在结果为 `in_scope` 时才关闭 Scope Session；blocked/unverified 结果保持 active，
允许修复缺失 mapping、工作区竞态或硬边界问题后继续使用同一 task-start baseline 复审。

`no_touch`/excluded hard-boundary 项无论是否带尾斜杠都按 root 递归匹配。Git status 的
stat-only tracked 噪声只有在相对 baseline HEAD 存在内容 Diff 时才进入 actual changed files；
Managed Workflow 的 ignored `codex_context`/`codex_artifact` 由其独立完整性合同管理并从源码
Scope 的 volatile evidence 中排除，避免旧 baseline coverage 被误认成本任务源码修改。

current v5 Session 走直接 shape/integrity fast load，不调用 legacy migration，也不为 load 重取 Git
repository identity。只有完整性有效的 pre-v5 Scope Session 进入 slow migration：旧合同按 allowlist 归一为 semantics v3，
退役 waiver/authorization/receipt/budget 字段被丢弃，旧 Dirty baseline 的 snapshot/patch hash 与
结构先校验，tracked patch fingerprint 继续相对原 baseline HEAD 复算，不能通过重抓当前工作树吞掉
任务修改。旧 Session 未记录 branch 时不根据相同 commit 猜测；它保持
`legacy_branch_unknown/unverified`，直到 `update-session` 在 HEAD 仍等于 baseline 且声明 branch
等于 live Git branch 时以 CAS 原子绑定。`head_reconciled=true` 只表示同分支 fast-forward；换分支、
divergent history 或 legacy branch unknown 均不声称已 reconciliation。
旧 snapshot 若整根裁剪了显式 hard-boundary volatile 内容且没有 task-start fingerprint，则保持
fail-closed；mtime 不能替代 `no_touch` 内容证据。仅非用户边界可通过正常 contract update 移除。

## Policy

`wuyong-policy-enforcer` 统一处理 path、shell、git、browser、knowledge/context write、
credential、production、irreversible operation、publish 与 external cost，输出
`allow|block|needs_user_decision`。当前工程任务直接授权必要的项目内 file create/write/delete、
test/build/lint/typecheck/formatter/codegen、已有 branch switch、普通浏览器
click/type/hotkey/right-click、项目内 knowledge/context/artifact 写入；这些动作不得二次确认。

本地 process lifecycle 不进入 Policy serialized request 或判定输入。Execution Adapter 在同进程
trusted registry 中绑定 task identity、PID、OS creation identity、executable 与 command digest；
只有 live registry identity 匹配时才能观察或停止 task-owned process，已消费 record、caller boolean、
复制/伪造 JSON 与 PID reuse 都不能建立 ownership。终止无关进程必须由 Host 将当前明确用户请求
绑定到 canonical Policy true-risk authorization。

未请求的 commit/push/publish/new branch、仓库外写入、生产 mutation、payment/external cost、
不可逆 external mutation 与 unrelated destructive action 仍要求当前指令；force push、PR creation
和 raw secret export 永久 block。用户当前指令已明确要求某个高风险动作时，可信 task context
只证明该 current request，不再要求第二个 confirmation token。destructive target parser、broad
root/home/unknown target、repository escape、`no_touch` 与 task-owned process identity 仍确定性校验。
其中 destructive/path 边界由 Policy 校验，task-owned process identity 由 Execution Adapter 校验。
Policy 不能替代 Scope final diff 或 Verification。
旧 command guard lifecycle/facade 已删除；命令观察 adapter 只提供输入证据，不能另行决定授权、
closeout 或 publish。

## Managed Workflow Admission

只在用户显式要求 workflow/recovery/persistence、需要跨会话恢复、长期正式 work-unit ownership、
复杂 recovery 或多个持续写入 work units 的持久协调时 admission。普通 temporary host delegation
保持 Direct、零持久化。兼容字段继续记录下列自适应恢复信号：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

这些阈值触发 change-hypothesis、replan、gather-evidence 或 progress summary，不再把仍有合理
新路径的普通本地可逆任务置为 terminal。只有用户显式预算耗尽、unknown non-idempotent
external outcome、生产/支付/凭据变更或不可逆外部动作触发硬停止。

`control-only` 是成功零写；`blocked|route-not-ok` 是失败零写。只有
`contract-required|full-runtime` 且 `task_persistence_required=true` 时初始化项目级状态。

Workflow Runtime 只管理 persistence、bounded recovery、host-agent adapter、path conflict、
work-unit state、evidence ledger、snapshot binding 与 unknown-outcome reconciliation。work
unit 校验 dependencies、allowed paths、acceptance、verification、ownership 和 budget。共享写
路径串行；宿主没有 delegation 时回退单 Agent；worker 不 commit/push，其结果不是完成证据。
contract 与 work-unit path 只接受仓库相对 POSIX 路径。state 更新锁固定为
`workflow-state.json.update.lock`，校验 path/descriptor identity、reparse、regular-file、single-link
及 POSIX owner/mode，并以 30 秒有界非阻塞重试失败关闭。Worker result 通过 descriptor-bound
read 摄取；assignment/result 显式状态迁移禁止 terminal 后重开或覆盖，`partial` 只允许同一
identity 继续推进到一个最终结果，仍不具完成权。

需要持久工程决策轨迹时，Wizard/host 只在 admitted Managed Workflow 出现实质工程 Decision 后，
于 canonical owner mutation 提交且释放锁后按需调用 `internal-runtime/decision-graph` 的 managed
adapter；没有实质 Decision 时不创建图文件。模型只提交 Decision candidate、公开的
`rationale_summary`、结构化 `outcome` 与真实 basis references；确定性 runtime 生成稳定 ID、拒绝
思维过程字段、校验固定节点/关系矩阵与因果环，并把 canonical record/projection 路径加入既有
`artifact_links`。它不复制 work-unit/assignment/worker/verification 状态，也不新增任务或 Decision
生命周期。Runtime 不反向导入 adapter，也不从 assignment/result/reconciliation 的状态锁内回调图
写入；Artifact 与 Verification 关系只在各自 canonical owner 提交后增量同步。Managed adapter 先从
canonical WorkUnit result 与 Provenance manifest 派生 Gate 验证执行对象；只有 Gate 自有的上下文与
单项验收收据可建立 `VERIFIED_BY`，单项验收状态与整体完成状态保持分离。

```text
canonical owners
      ↓ 只读引用
immutable Decision / relationship records
      ↓ deterministic rebuild
non-authoritative graph projection
```

因果查询将存储关系规范化为“原因 → 受影响对象”：`BASED_ON` 等依赖关系按 target→source，
`CAUSES|PRODUCED|VERIFIED_BY` 按 source→target。`trace` 可正反遍历；`impact` 只报告 direct/
transitive 影响并标记 projection review required，不修改其他 owner；`find_precedents` 只做结构化
候选生成，并明确区分 `planned_outcome`、WorkUnit/Artifact 规范引用与原样 Verification 结果。

## Snapshot 与 Resume

admitted workflow 将唯一 current snapshot 写入：

```text
codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

Task Context 使用 exclusive create 或 revision + full Markdown digest CAS，并通过 lease 或等价
保护限制并发 writer。snapshot 与 canonical workflow state 绑定 project/task/route/slice/
workflow/run/state path/state digest。current v4 的顶层 `snapshot.route` 必须与
`managed_workflow.route_id` 相等；该交叉不变量同时由保存、Markdown 解析和 Resume
validator fail closed 校验，不能用自洽重算的 snapshot checksum 绕过。失败保留旧 snapshot。

checkpoint 更新把既有 current snapshot 作为 historical CAS base：它的 schema/envelope、revision
和完整 Markdown digest 仍须校验，但 Workflow 合法推进后，不再错误要求历史 snapshot 的旧 state
hash 等于 live canonical state。driver 提供的新候选必须在写入前绑定当前 canonical state，原子替换后
再次按同一 current state 复验；错误 current state 或错误 revision/digest CAS 都在替换前失败且不改写旧快照。

checkpoint admission 直接消费 Wizard 的 current managed route：`execution_mode` 与
workflow/persistence/artifact 三个门槛确定执行模式，`required_route_skills` 绑定 Workflow
Runtime；准入后正常 project-local context/artifact checkpoint 自动允许，不做逐次 Policy 或用户
确认。进程内 object 只绑定 route/state/digest/CAS 完整性，不是用户 receipt。旧
`execution_decision`、`required_contract_fields`、`workflow_control_gate_status` 和顶层
authorization 副本不再是准入条件；完整工作边界由 admission v2 的 canonical
required/missing boundaries 校验。

POSIX 使用 anchored descriptor、`O_NOFOLLOW`、flock 与 inode revalidation；Windows 使用
verified-parent handles、reparse rejection、named mutex 与 handle-based atomic replace。
缺少安全原语时 fail closed。Resume candidate discovery 安全读取轻量 snapshot metadata inventory；
存在 unfinished shortlist 时，completed history 不逐个完整加载 workflow state，只有 shortlist 和
最终选中项做 secure canonical validation；若所有候选都 completed，仍按候选验证必要 state。
evidence rank 与 recency 分离：latest 只有在 workspace/branch/workflow/同语义证据明确时用于打破
平局；同仓同 branch 的不同业务目标无 dominance 时返回 ambiguity。Resume 只读校验 snapshot、state、binding 与 CAS metadata，再回到
Wizard；省略 task id 时按 explicit id > active valid lease matching workspace > current
workflow/run identity > branch/worktree match > latest valid incomplete 的 dominance 自动选择。
正常 HEAD、branch 与 dirty workspace drift 自动 reconciliation 并标记受影响验证；只有两个候选
同等可信且会产生不同业务结果时才询问，不产生第二套状态机。

恢复默认只加载 minimal bootstrap：raw evidence 只按 link 取用、额外上下文按需加载、完整
history 和全部 Skill 文档均不默认加载。

旧 `TASK_CONTEXT_ROOT/shared-memory` 的 JSONL、dedupe 与 HOT/WARM/COLD 投影不再初始化或召回；
canonical snapshot/resume links 由 Task Context 持有，manifest/claim/source integrity 由 Artifact
Provenance 持有，不保留第二套 context index、state machine 或 dedicated runner。

## Artifact 与 Knowledge

Artifact Provenance 在 admitted Managed Workflow 或显式 material proposal 时启用：

```text
raw log/trace/screenshot/video/JSON/binary -> ARTIFACT_ROOT
summary/manifest/handoff/links             -> CONTEXT_ROOT
```

它只接受 canonical repo/context/artifact roots 下的仓库相对 POSIX 安全路径；从同一 anchored
read 校验 path/size/object/ancestor identity、artifact SHA-256、trace metadata 与 manifest
闭包。claim 使用 `evidence_refs` 绑定 manifest id/path/size/SHA，knowledge proposal 的
`source_links` 绑定同一 manifest digest。真实 bytes 的确定性 secret scan 不能由调用方自报
redacted 绕过；仓库当前没有 restricted-evidence platform adapter，因此 restricted 输入固定
fail closed。knowledge 只可作为带 material rationale 的 `verified|assumption|not_knowledge`
proposal；普通任务不自动沉淀。Correction 仅在用户明确纠错、同一错误重复、稳定项目 gotcha
或显式要求时生成 proposal，不能把一次失败升级为长期规则。

## Verification Gate

Gate 发现项目原生 test/lint/typecheck/build，记录命令、完整 exit code、output captured/
truncated、oracle type/status、风险相关的 source/test 与 Changed File/Acceptance evidence，以及
final actual diff 的 scope compliance。状态只允许：

```text
pass | partial | blocked | unverified | waived_by_user
```

对项目标准 test/lint/typecheck/build/compile/validator，工具合同明确时 `returncode == 0` 是合法
`exit_code` oracle。若结论只依赖该 authoritative exit code，`output_truncated=true` 可以
`pass` 并附 diagnostic warning；只有判断依赖被截断的具体输出时才重跑或保持 unverified。
文档、配置、图形、小型重命名等不因缺 source/test pair 或逐文件形式 mapping 而失败；无法解释
的 actual changed file、真实非零/timeout、`no_touch` 或 repository escape 仍阻断。

验证命令产生 snapshot、generated code、lock metadata、formatter/golden file 等合法变化时，重新
抓取 actual diff、分类新变化、纳入最终 scope 并重跑受影响验证；不要求 pre/post
`task_diff_sha256` 绝对相等。cache/coverage/build/tmp 等 volatile output 从源码审计排除。

Runner 一次流式捕获生成统一 `CommandEvidence`；Scope 生成 canonical `FinalScopeAudit`；Gate 只
消费两者，不重新解释同一 Diff。generated reconciliation 在 pre/post/stability observation 之间
复用纯 reclassification；稳定时收敛，持续 mutation 写 `unverified`。

public API、protocol、persistence format、security、authentication、authorization、concurrency、
resource lifecycle、state machine、data migration、broad cross-module refactor 或 release readiness
建议 fresh independent review；宿主支持真实 subagent 时使用 fresh reviewer，不支持时 self-review
+ targeted tests + risk note 仍可完成。只有用户明确要求“必须独立 reviewer 验收”时才把 reviewer
设为硬条件。CLI、Codex 和 Host adapter 使用同一 Verification 逻辑；命令结果和 review 都使用
可序列化、可复算的结构化 evidence，不存在另一套 opaque route admission 或进程内 receipt 生命周期。

注册的 `wuyong-verification-gate` 持有唯一 completion contract；未注册的 `internal-runtime/
verification` 与 `internal-runtime/test-evidence` 仅执行 schema、mapping 和 evidence 计算，不另建
route、review lifecycle 或第二个 PASS 判定层。
Managed admission v2 直接进入 `workflow_orchestrator.py` 与 `autonomous_loop.py`；不再经过旧
dispatcher 的 initialize/attempt/result facade。HMAC、预算、deadline、state seal、usage、
reconciliation 和 Verification 约束由这些 canonical runtime 与 Verification Gate suites 覆盖。
验证编排分 Tier-1 Smoke、Targeted、Full。Quick 不嵌套完整 Scope/Verification/Task Context；Full
保留全部 leaf 覆盖但去除 wrapper/aggregator 重跑。同一 suite 进程内，非 CPU resource class 使用
进程全局锁，同 class 的 Git/index/process/global filesystem 检查串行；该锁不按 repo key 细分，
也不协调外部同时启动的 suite。性能修复没有提高 outer timeout。
Windows SafeNet 路径由 `run_all_checks_protected.py` 创建仓库外字节码缓存，并把命令行（CLI）参数
固定传给 `run_all_checks_effective_protected.py`；受保护的 `run_all_checks.py` 仍是唯一执行器、状态
分类器和摘要生成器。固定启动器（bootstrap）在任何检查执行前，以 sidecar 内固定的规范化换行后的
UTF-8 整文件 SHA-256 绑定人工维护源码并在读取前后复核，同时以抽象语法树（AST）只读解析源码内
唯一的静态投影 literal；受保护基础计划与生效计划摘要只从该 source-owned literal 取得并校验。它不导入或执行
`.source`；唯一允许补入的节点是规范
固定的 `decision-graph-selftest`，其余名称、顺序或 `CheckSpec` 差异全部失败即阻断（fail closed）。
仓库没有该 SafeNet 镜像的合法物化器，兼容层不提供写入式同步，也不维护第二份检查编排；镜像
未来已含完全一致的 Decision Graph 检查时，补充逻辑自动不执行（no-op）。
Linux、macOS 与普通 POSIX 的正式命令行直接执行人工维护的
`python3 scripts/run_all_checks.py.source ...`；Windows SafeNet 的正式命令行继续执行
`py -3 scripts/run_all_checks_protected.py ...`。POSIX 直接执行人工维护计划；Windows 生效计划通过
源码拥有的静态投影绑定到同一检查语义，内部受保护镜像 `scripts/run_all_checks.py` 不再作为独立
用户入口。`audit_skill_cluster --include-all-checks` 复用同一生效计划加载器。Decision Graph 保持
CPU 可并发检查并使用 600 秒单项超时；两条入口的全局默认均为 300 秒，其他检查的预算不变。
Check Version behavior wrapper 对完整的 20 项 Git 关系回归使用 360 秒 outer containment；真实 Windows 运行约 213 秒，内部命令 timeout、只读边界、状态聚合和失败 oracle 不变。

## 地图与外部资料

Code Map 与 Business Map 通过内部 `wuyong-graph-ir/v1` 交换稳定英文键的 Node、Edge、Evidence 和
增量 ChangeSet。Code adapter 保留 legacy 中文格式双向投影，Python 优先使用标准库 AST extractor，
其他语言或语法错误继续作为 regex candidate fallback。Business adapter 保留 legacy payload、
Source/Claim authority、显式 alias/same_as/conflict 与时态区间，并将引用到的 Code 节点投影为保留
origin provenance 的 namespace-safe proxy。六类 cross-domain edge 必须闭包引用 Source 与 Claim；
静态关系保持 candidate，不被图谱提升为运行时 verified。Graph query、SQLite index、community/context
summary 都是可重建 projection，不拥有事实或 completion authority；普通 Direct 小任务为零 graph load/query。
Graph evidence 的稳定 source identity 不包含 commit/capture；具体 Observation ID 绑定 digest、commit
与 capture/extractor semantics。ChangeSet 先把 `add_evidence` 加入 candidate evidence set，再校验同批
node/edge 引用；同 ID 异 payload 冲突，node 删除缺少显式 incident-edge 删除也冲突。

Code Map 对源码结构、route、component、dependency、test candidate 做可复算图谱，并要求前端
page/component 具有非空 evidence refs 与闭包引用；Business Map 对页面/控件/业务语义/导航与
manual testcase mappings、source registry、claim/source、adoption/no-vendor 做治理。External
Intake 复用 canonical source/claim linter，空 claims、review-required adoption、类型绕过和 vendor
token 变体均 fail closed。两者的静态候选不是完成证据；外部资料不可访问、来源不足或 adoption
需 review 时保持 review-required/未验证。领域自然语言触发由 route engine 的复合谓词决定，
普通只读/非开发 Direct 任务不会加载两者。development write task 在 code freeze 后进入 Wizard
knowledge accumulation checkpoint：以 final actual diff 做 Code Map touched-scope incremental sync，
再做 material evidence assessment 和 Business Map Candidate→PROMOTE；缺图只做 partial/bootstrap，
不触发 full BUILD。Canonical Business Map 变化才 PROJECT；Business Knowledge 仍只读且仅在当前任务确实
需要 external domain evidence 时 conditional activation。Map writer 由主任务串行持有，worker 只能回传
observation/candidate/evidence，sync failure 使 overall status 为 partial，no_touch/readonly 可 waived。

Development knowledge artifact 只有同时出现在 task-local `owned_files` 候选和 canonical Map
ownership evidence 中才归类为 `generated_or_tool_output`。Code Map 使用 exact generator allowlist、
canonical manifest path 与 artifact SHA-256/bytes；Business Map 只接受固定 canonical files、闭合的
admission transaction 或 projection/page manifest，不按目录前缀授权。`owned_files` 本身没有授权权，
tamper、unknown generator 与非 canonical 文件保持 unrelated；`no_touch`、excluded 与 readonly 始终优先。

Business Knowledge 是严格后继流：每个 `discover|status|plan|next-research|research|update|render|validate|run`
动作先从调用时 `Path.cwd()` 或显式 `--business-map-root` 解析并验证 Business Map；显式无效、默认
缺失或多候选分别 fail closed，且缺失时不创建输出、不启动联网。它只读 Business Map，将实体和缺口
按 review relevance 分成 standalone Topic、supporting entity 与 excluded，再按显式 conceptual key/
关系合并 Topic 并复用 Business Map hierarchy 建立 navigation taxonomy。`plan` 只规划；
`next-research/update/run` 根据 coverage、conflict、freshness 与 current-sensitive claim 返回紧凑 Host
research packet；Host 使用真实 Web/Search 后，`research` 沿具体 Question/Query evolution 建立
Source→Claim→Synthesis provenance，并重复 gap/research 轮次直到 target、关键 support/conflict 和
material-review diminishing-return stop rule 同时满足。结构化 JSON/JSONL/`wuyong-graph-ir/v1` 是事实层；
带 authority classification 的 Review Pack 与可离线重建的 Knowledge Article HTML 是派生层。L3 保持
确定性 Review Ready，L4 另经 Expert Depth gate；研究只产生 Business Map adoption proposal，不直接回写
Business Map。普通 README、单文件 bug、格式化或重构不触发该领域路由。

Business Map 的 lightweight CONTEXT 是可重建语言包：仅在 Business Map build/update、ontology/vocabulary
更新或显式 refresh 时，从 committed canonical nodes/edges/aliases/conflicts 生成
`projections/CONTEXT.md`。PROJECT 固定按 Knowledge Page → per-entity/scope Coverage → CONTEXT →
projection manifest/check 排序并绑定同一个 committed canonical digest；prepared/publishing transaction
不得写最终 projection。Important Ambiguities 只消费 canonical Conflict Registry 中符合 projection closure
的 unresolved conflict，不遍历历史 Decision 猜测冲突。文件头绑定 source manifest/hash/version，`check` 重新计算并
逐字比对；stale、人工追加或 unsupported content 阻断。空 Map 不创建投影，CONTEXT 不拥有 claim/source
authority。

Business Map 知识生命周期统一为 `BUILD|MAINTAIN|PROMOTE|PROJECT`。强模型把显式建设、任务观察、
用户输入、Code Map、runtime 或 Business Knowledge research 组织成 Candidate Pack；
`business_map.py` 只协调 deterministic bootstrap/admission/freshness/projection/validation。Admission
区分 Candidate schema valid、Candidate admissible 与 Prospective Business Map valid；v2 是当前严格合同，
未 committed v1 只有在 target、namespace 与 action 都可唯一推导时才显式 normalize 为 v2，原始 artifact 保持 v1。
Prospective snapshot 复用 canonical validators，PASS 后才以 `prepared|publishing|committed|failed` 轻量 transaction
发布 owned files 和 Decision。只有 prepared/publishing 可恢复；committed 是 terminal，重放只校验 Candidate/
Transaction/Decision identity 与 digest 并返回历史 Decision，绝不比较或改写后来演进的 canonical state，且不依赖 staging。
PROMOTE/MAINTAIN/PROJECT 由 KB-wide 独占文件 writer lock 串行化。Crash 后按 before/after digest 与 progress 完成发布；不准入
Workflow Runtime，也不因 Candidate 已持久化而永久阻断。

Admission 按 Source→Claim→Identity→Ontology→Dedup→Conflict→Evidence qualification 给出
`ADMIT|SUPERSEDE|CONFLICT|REVIEW_REQUIRED|REJECT`，并由 machine-readable action contract 约束各 record
type 的 add/update/supersede/conflict/reject/defer transition。Candidate 的 target KB identity 绑定稳定
namespace/domain/manifest identity 而非绝对路径，阻断跨 KB 污染；Business Knowledge proposal 保留来源
Business Map identity。Entity identity 统一为 `namespace+type+canonical_key`，不按 label 合并。Predicate
cardinality/value semantics 由 ontology 声明；只有 single-valued predicate 在重叠有效期出现不同 object
才自动 conflict，未声明 single 的 multi-safe facts 可共存，禁止 last-write-wins。
所有未解决的 claim value、entity identity、relationship、verification 或显式 conflict 都写入 canonical
`index/conflicts.md`；Decision 只记录 admission outcome 并以 `conflict_id` 引用该长期 authority。

MAINTAIN、PROMOTE source update、source supersession 与后续 refresh 共用 dependency invalidation primitive；
Source digest/version/state 改变先把依赖 claim/entity/relation/page/CONTEXT 标 stale/review_required，同 Pack
只能恢复重新形成 evidence closure 的 Claim 及其直接依赖。Coverage 以 Entity/Business Scope Object 为
单位输出十维状态、aggregate 与 business_scope gap，不与 Business Knowledge Review Ready Coverage 合并。
Knowledge Page 的自然语言由强模型撰写，manifest 对 claim/source/entity/relation/gap 做闭包和 digest
校验。所有 operation 分开报告 execution status 与 knowledge status；BUILD 结构成功但 coverage 不完整时
knowledge 仍是 partial。

显式 Business Map BUILD 的 completion marker 只在 bootstrap、PROMOTE、PROJECT 与 VALIDATE 的执行链成功后，
通过 KB-wide writer lock 和 atomic write 设置；knowledge partial 不等于执行失败，但 PROJECT/VALIDATE hard
failure 不得提前声明 completed。Code Map development merge 对 evidence/node/edge canonical ID 唯一合并，
merged graph 在写入前必须通过 duplicate/provenance validator；重复 sync、delete 与 rename 不得留下重复或旧 current identity。

## Context / Invocation / Prompt Governance

公开 capability 用 `user_entry/model_discoverable/internal_only` 三轴表达 invocation；版本 Registry 只表示 public/installable inventory。`context_governance.py` 分别计算 catalog-resident、activation、conditional 和 active-total cost；CI 只对显式 accepted baseline 做 regression，历史 milestone 独立报告。Context Pointer 由单一 registry owner 和 Skill compact reachability 连接；Vocabulary、environment-cache candidate、no-op/native overlap 与 unmeasured behavior delta 由静态审计。Candidate 不自动删除，authorization/evidence/path/state invariant 受负向 fixture 保护。

## Registry、安装与生成

```text
wuyong-skill-versions.md -> public/installable installer inputs
internal-modules/registry.json -> lazy route inputs
component capability metadata -> generated registry projections
```

生成脚本只投影事实，不反向发明版本、数量或路径。安装器安装 6 个 public/installable Skill；
被删除 alias 只在集中 legacy normalization 数据中转换，不加载旧目录或增加生命周期。
根 Skill 的 `skill.capability.json` 直接承载 hybrid manual/generated 投影；已删除无人同步的 Workflow
capability `.source` sidecar，避免第二个手工事实源。

## 失败语义

- 范围/权限不足：执行前 `block|needs_user_decision`。
- CAS、lease、identity、symlink/reparse 或绑定冲突：fail closed，旧状态保留。
- unknown outcome：先 reconcile process/result/artifact identity，不能盲目重试。
- 同 failure fingerprint 3 次或 2 次无进展：停止循环并重新评估。
- 验证不完整：`partial|blocked|unverified|waived_by_user`，不能宣称 pass。
- commit/push/publish 只按当前用户授权；本仓维护落在 `main`，永不 force push、永不建 PR。

## 更新触发器

执行链、状态机、数据流、授权边界、持久化、恢复、并发、失败语义、Verification 或发布规则
发生变化时，同一提交更新本文件和 `CHANGELOG.md`。
