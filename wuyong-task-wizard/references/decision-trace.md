# Managed Decision Trace

本 reference 只在以下情况按需加载：已经准入的 Managed Workflow 出现需要持久追踪的实质工程
Decision，或用户明确查询既有 Managed Workflow 的先例、影响范围或双向因果链。它不是普通启动资料，
也不改变 Direct Execution 的零 Managed-state 合同；通用最近三次 Session Store 不触发本图。

## 激活边界

- 必须先存在 `contract-required|full-runtime` 的 Managed admission 和 canonical workflow state；
- 只有实质工程 Decision 才激活记录；没有实质 Decision 时确定性返回 no-op，不创建图文件；
- 显式 precedent、impact 或 trace 查询可以读取既有记录，但不能借查询创建 Task、Workflow 或 Decision；
- 普通澄清、临时 helper、局部实现选择和 Direct Execution 不加载 Decision Graph。

## 衔接顺序

```text
canonical owner commit succeeds
          ↓
Wizard / host post-commit composition
          ↓
managed Decision Graph adapter resolves canonical references
          ↓
immutable Decision / relationship records
          ↓
rebuildable non-authoritative projection
```

适配器只在 Workflow Runtime 的 canonical mutation 已提交并释放状态锁后运行，再重读 workflow
revision 并执行一次批量图变更。不得从 assignment、result ingestion 或 reconciliation 的锁内回调
Decision Graph；不得新增 callback registry、事件日志或第二套恢复状态。

## 身份与权威边界

- Graph 中的 Task 是当前 Managed Workflow execution 的引用投影，由 `workflow_id + run_id` 派生，
  不创建新的 task id 或 Task 生命周期；
- WorkUnit 引用由 `workflow_id + run_id + work_unit_id` 派生，状态、assignment 与 ownership 仍只从
  Workflow Runtime 读取；
- Claim/Source、Policy、Artifact 和 Verification 分别由 Business Map、Policy Enforcer、Artifact
  Provenance 与 Verification Gate 提供 canonical reference；模型不能自行拼接或升级这些引用；
- Runtime `artifact_links` 只是链接，不自动成为 Artifact 节点；只有通过 Artifact Provenance manifest
  解析出的 `artifact_id` 与摘要才能建立 `PRODUCED`；
- Verification 关系只能绑定 Verification Gate 的真实 acceptance-criterion 结果，worker result、命令
  exit code 或 reconciliation receipt 不能被转换成 `pass`。

Decision Graph 只拥有公开的工程 Decision 记录、固定关系、完整性校验、查询和可重建投影。Decision
candidate 的字段级合同以 `internal-runtime/decision-graph/` 内的 schema 与源码为唯一事实源，本
reference 不复制。任何思维过程、隐藏推理、scratchpad、原始推理 token 或模型置信度都不得持久化。

## 查询与同步

新 Decision 由 `activate_managed_decision_trace` / `capture_managed_decision` 在同一次图变更中绑定真实
basis 与受其触发的 WorkUnit。Artifact Provenance 或 Verification Gate 后续提交后，再由
`sync_managed_decision_graph` 增量连接 `PRODUCED` 与 `VERIFIED_BY`；同步失败不改写各 canonical
owner 已提交的事实，必须如实报告并使用最新 revision 重试。

进入 Gate 前，host 使用 `build_managed_verification_subjects` 从当前 Workflow result digest 与 Provenance
manifest 派生验证执行对象（verification subjects）。Gate 负责生成可复算的验证上下文收据
（verification context receipt）和单项验收收据（criterion receipt）；Graph 只核对并引用这些权威收据。
Verification 引用分别表达单项验收状态（criterion status）与整体完成状态（completion status），单项
结果不能替代整个任务的完成判定，Graph 也不会把任一状态自行升级。

跨进程恢复使用 Gate 拥有的不可变结果收据。Managed adapter 在 Workflow 状态锁内重新确认 revision，
调用 Gate owner API 生成严格公开投影，通过安全 I/O 发布到当前 workflow/run 的固定
`verification-results/` 目录，并借 Workflow Runtime 的 CAS 附加 `artifact_links`。收据发布后若图或链接
提交中断，后续显式 `sync_managed_decision_graph` 会有界扫描目录、重放校验并幂等补齐；不存在后台回调。

Managed CLI 不开放底层 `register-node` / `link` 写入；这些 primitive 只供 library/selftest 使用。正式闭环
必须经 owner-aware 的 Decision capture、verification subject 构建和结果同步，模型不能绕过 canonical
reference resolution 自行拼接节点或关系。

`trace` 支持正反因果遍历；`precedents` 生成结构化候选并原样携带已有的实际验证结果，尚无结果时
保持为空，宿主模型可在候选之后做语义重排；`impact` 只报告 direct/transitive 影响与复核需要，不修改任何下游对象状态。投影损坏
或缺失时可从不可变记录重建，投影从不成为新的事实源。
