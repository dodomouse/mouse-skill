# Integration With Task Wizard

`wuyong-task-wizard` 是唯一公开任务执行入口。`wuyong-task-context` 只作为内部
provider，不自行形成第二套 lifecycle、公开菜单或恢复入口。唯一公开的工程项目恢复
alias `wuyong-task-resume` 只调用本 provider 的 canonical reader，并归一化回 Wizard。

## Activation

- Direct Execution：`task_persistence_required=false`，不加载本 module，不创建 Managed snapshot/
  workflow state，也不因 canonical snapshot 不存在而阻断最终回复。通用 Wizard Session Store
  独立保存最近三组 bounded archive，但没有 task id、CAS/resume 或本 module 写入权限。
- Managed Workflow：先完成 Workflow Admission。只有 decision 为
  `contract-required|full-runtime`、`task_persistence_required=true` 且目标位于项目内、未命中
  `no_touch` 时，才加载本 module 并创建首个 project-local snapshot；不产生逐次写入确认。
- `control-only`：成功 no-op，保持 `no-runtime-artifact`，不创建快照。
- `blocked` 或 `route-not-ok`：失败且零写，不能作为成功 no-op 返回。任务规模或内部
  分类名称本身不构成写入授权。

## Current Managed Write Binding

snapshot write capability 只能沿以下内部链路产生：

```text
current Wizard managed route packet
  + workflow_wizard_bridge admission v2 decision
  + checkpoint admission v1
  + canonical workflow state path
  → checkpoint driver v3 安全重读 state，并从 state/admission 自动物化 workflow checkpoint binding v1
  → 可选 --workflow-binding 只做 exact 一致性审计
  → driver 做 route/admission/Policy/state/持久化门槛一致性校验
  → bind_managed_checkpoint(..., project/task/workflow binding/state digest)
  → TrustedPersistenceBinding
  → save_snapshot(..., authorization=binding)
  → v4 exclusive create 或 bound CAS update
```

这个 process-local object 是自动生成的完整性 binding，不是用户确认、Host gate 或 completion authority；当前任务一旦准入
Managed Workflow，正常 project-local context/artifact checkpoint 默认允许。

current managed route 只要求 `execution_mode`、workflow/persistence/artifact 三个门槛、
nested `policy_decision`、`required_route_skills` 和布尔 `can_write_by_default`。
`execution_decision`、`required_contract_fields`、`workflow_control_gate_status` 与顶层
authorization 副本属于退役 route envelope，不参与准入。执行模式由
`execution_mode` 唯一表达，授权由 nested Policy 唯一表达，完整工作边界由 admission v2 的
canonical `required_boundaries`/`missing_boundaries` 校验；route、decision 和 admission
仍全部进入 domain-separated digest 绑定。

实际 checkpoint 入口固定为
`wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/wizard_context_checkpoint.py`。
最小调用与输入顺序如下；省略的 Slice/intent 参数仍必须先满足各自合同：

```text
workflow_wizard_bridge.py admit-route
  --route-packet ROUTE.json
  --implementation-root ROOT --project-slug PROJECT --task-id TASK
  → ADMISSION.json（包含 bound checkpoint admission v1）

读取并校验 canonical workflow-state.json
  → STATE_RELATIVE_PATH + STATE_SHA256

wizard_context_checkpoint.py
  --implementation-root ROOT --project-slug PROJECT --task-id TASK
  --route-file ROUTE.json --admission-file ADMISSION.json
  --event EVENT --state-relative-path STATE_RELATIVE_PATH --state-sha256 STATE_SHA256
  --snapshot-file SNAPSHOT.json
  [--workflow-binding-file OPTIONAL_EXACT_AUDIT.json]
  [--expected-revision REVISION --expected-digest FULL_MARKDOWN_DIGEST]
```

首次 exclusive create 不传最后一组 CAS 参数；更新必须成对传入。可选 workflow
binding 只能审计 driver 从 canonical state/admission 派生的结果，不能取代派生过程。

`workflow_wizard_bridge admit-route` 的 checkpoint context 参数
`--route-packet`、`--implementation-root`、`--project-slug`、`--task-id` 是
all-or-none；完全不提供时保持旧 admission wrapper 的 exact 结构。提供时新增 exact
`wuyong-checkpoint-admission/v1` envelope：以 domain-separated canonical JSON
SHA-256 绑定 canonical root、project/task、route packet/id、Slice Contract/id、
intent、admission v2 decision 与 binding core。driver 从 canonical state path、
安全重读并验证的 state 与 admission 自动物化 exact
`wuyong-workflow-checkpoint-binding/v1`，把 workflow/run/slice/status 关联到该
admission binding digest。`--workflow-binding` 仅是可选 exact 一致性审计输入；
提供时不一致即 fail closed，生产调用方无需手工构造 binding。

trusted persistence binding 是绑定 project/task/root、route/admission、
workflow/run/slice/status 与 state digest 的进程内 API marker，不可序列化/持久化，
也不是公开 schema 字段；不得从 CLI、JSON、环境变量或普通调用方输入。
低层 snapshot CLI/direct `save`、直接调用 engine、重放旧参数，或缺少 binding 的请求，
即使 snapshot payload 与 CAS 参数本身合法，也必须拒绝且零写。非工厂 binding、
non-managed snapshot 或 snapshot status 与回执不一致同样拒绝。Direct 与
`control-only` 不请求 binding，只返回成功 no-op；`blocked`、`route-not-ok` 和不一致
route/admission 返回失败且零写。

trusted persistence binding 只是 fail-closed API discipline / accidental-misuse guard，不是同进程
tamper-resistant security capability。能够执行任意同进程 Python introspection 或
`object.__setattr__` 的代码处于信任边界内，可能构造或改写对象；文档不得把它描述成
对抗同进程任意代码的安全令牌。

## Canonical Snapshot

Managed admission 后的唯一当前任务快照位于：

```text
<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

所有调用方必须显式提供 `IMPLEMENTATION_ROOT` 和 `project_slug`。写入与精确恢复还必须
提供 `task_id`；只读 alias 省略 task id 时由 canonical reader 按 active lease、workflow/run、
branch/worktree 与 latest valid incomplete snapshot 的 dominance 自动选择，禁止扫描其他工程。
workflow/run identity 必须成对存在并同时匹配；半对不参与 dominance。损坏 inventory entry
隔离为 diagnostics，不阻断唯一有效 dominant candidate。Alias 将 canonical preflight 交给
`wizard_resume_preflight_bridge.py`，生成 `not_run` verification actions 与 CAS-bound
checkpoint update action，不能只透传字段或冒充验证已执行。
首次保存使用 exclusive create；后续保存必须携带最近一次
成功 save/resume 返回的 `revision` 与完整 Markdown `digest` 作为 CAS 条件。保存失败时
保留旧快照，成功后 snapshot 目录只保留 `current-context.md`，不创建 backup 或 history。

CAS update 会把既有 current snapshot 视为 historical base，并完整校验它的 snapshot
schema/envelope、`revision` 与完整 Markdown `digest`。Workflow state 在两个 checkpoint
之间可以合法推进，因此不会要求 historical base 中已被替换的 `state_sha256` 仍与 live
canonical state bytes 相同。相反，driver 输入的 `--state-sha256` 必须匹配当前 canonical
state，新候选必须严格绑定该 state；原子替换后重新读取的 current snapshot 也必须再次严格
通过当前 canonical state 引用校验。错误 state 在 save 前失败，错误 revision/digest CAS 在
replace 前失败，两类失败均保持旧 `current-context.md` 字节不变。

新写入 schema 是 `wuyong-project-task-context/v4`。legacy v3 只允许安全
resume/list/validate；从 v3 继续必须重新通过 v1 admission、由 driver 自动物化的 v1
workflow binding 与 driver v3，取得绑定当前 state/identity 的 trusted persistence binding，并使用 v3 最近 revision + 完整
Markdown digest 做 CAS。成功迁移写出 v4；v3 不能被无绑定 direct save 原地续写。
v4 不支持向下改写。若回滚 Workflow Runtime 或 Task Context，必须保留原始 v4
`current-context.md`，并恢复或继续使用兼容 v4 读取的代码后再 resume；禁止用旧 CLI、
旧 schema 或手工覆盖把 v4 重写为 v3。

Managed snapshot 若引用 workflow state，canonical 项目相对路径必须是：

```text
codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json
```

每次 resume/list/validate 都重新打开并复验该文件：大小不超过 16 MiB、是 regular
file、不是 symlink、inode identity 在读取前后保持一致，并对重新读取的 bytes 重算
SHA-256。canonical `gpt56-runtime-v1` state 顶层校验 `workflow_id`、`run_id`；checkpoint
`slice_id` 绑定 state 的真实 `admission_id`，存在 `snapshot_binding.slice_id` 或 work-unit
投影时还必须与 canonical `work_units` 一致。legacy state 才读取历史顶层 `slice_id`。canonical state
path/bytes digest 同时进入 workflow binding、admission、v4 snapshot 与 trusted persistence binding 校验，
因此跨 project/task/route/slice/workflow/run/state namespace 的 replay 或替换必须在
写入前失败且零持久化。

current snapshot 与 workflow state 都必须通过平台安全存储 adapter 从已验证父目录
重新打开。POSIX 使用 `O_NONBLOCK|O_NOFOLLOW` anchored descriptor；Windows 使用
verified-parent handle 相对打开并拒绝 reparse point。读取前同时检查打开对象/目录项的
regular-file 类型和身份，读取后再次检查身份及 size/mtime/ctime；路径替换、
FIFO/device/socket、junction/symlink、读中变化或 identity drift 一律 fail closed。

这些 digest 是无密钥 SHA-256 完整性绑定，不是数字签名、HMAC、nonce 或 freshness
机制。它们不能认证可同时改写全部 packet/state 并重算 digest 的攻击者，也不能单独阻止
同一 exact binding 的旧 packet；当前边界依赖 canonical namespace、secure descriptor
revalidation、不可持久化 trusted persistence binding 与 revision+digest CAS。需要外部真实性时必须使用独立
可信签名或 attestation。

## Checkpoint Timing

已通过 Managed admission 的任务在以下边界保存完整 current snapshot：

- admission 完成并建立 runnable contract 后；
- decision、assumption、授权、phase、blocker 或 next action 改变后；
- 一批文件写入、验证结果、review 结果或 agent result 被主 Agent 接纳后；
- 用户输入边界、handoff、PreCompact、受控停止与最终回复前。

快照只保存恢复所需的 bounded Markdown summary 与 machine-readable control block。
raw logs、terminal transcript、trace、截图、完整 JSON dump 和 secret 不得进入
`codex_context`；原始证据只能进入 `ARTIFACT_ROOT`，快照通过清理后的 links 引用。

## Completion

快照、checkpoint、resume、worker result 或 cache 都不是完成证据。最终状态仍由
Verification Gate 根据 Acceptance、真实验证命令、结果与未解决 blocker 判定。
完成态需要双重 authority：snapshot 只有在 `validation.status=pass`、
`validation.completion_decision=completed`、`validation.pending=[]`、
`blockers=[]` 且 acceptance matrix 全部为 `pass` 时，才允许
`status=completed|closed`；对应 workflow state 还必须同时为
`status=closed_done`、`completion_decision=done`。任何单侧结论都不足以保存完成态。
该双重证明仍由 Verification Gate 收口，不建立第二条完成旁路。

旧的全局 task-number、queue 和 standalone lease 命令已从当前 Module 删除；当前
Managed Workflow、Resume 和 checkpoint driver 都不能调用第二套生命周期。
