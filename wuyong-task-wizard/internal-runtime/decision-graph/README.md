# Decision / Execution Graph

Decision / Execution Graph（决策/执行图）是 admitted Managed Workflow（已获持久化准入的工作流）使用的未注册确定性运行包。它保存不可变的工程 Decision 记录和关系事实，并生成可删除、可重建的图投影；它不是公开 Skill、内部 Module、通用知识图谱或新的工作流状态机。

![Decision Graph 架构边界](architecture.svg)

阅读方向为自上而下。Decision Graph 只引用既有权威对象，不接管它们的数据或状态：

- Wizard 决定是否准入 Managed Workflow；普通 Direct Execution 不加载本包，也不创建任何图文件。
- Workflow Runtime 继续拥有 WorkUnit、assignment、lease、CAS（比较并交换，用修订号防止并发覆盖）、恢复和 workflow state。
- Business Map 继续拥有 Claim 与 Source；Policy Enforcer 继续拥有 Policy；Artifact Provenance 继续拥有 Artifact；Verification Gate 继续拥有完成判定。
- 本包只拥有 Decision 记录、固定关系语义、完整性校验、查询和可重建投影。

Managed integration 是 Wizard/host 的 post-commit（权威写入成功后）组合：canonical owner 先提交并
释放自身锁，`managed_integration.py` 再安全重读 state 与 revision、解析规范引用并执行一次批量图
变更。Workflow Runtime 不反向导入本包，也不在 assignment、result ingestion 或 reconciliation 的
状态锁内回调图写入。

## 因果链

关系先按字段语义保存，再统一解释成“原因 → 受影响对象”：

```text
Task T1 ─────┐
Claim C1 ────┴─> Decision D1
                   └─> WorkUnit W1
                         └─> Artifact A1
                               └─> Verification V1
```

存储方向仍使用可读谓词，例如 `Task --CAUSES--> Decision`、`Decision --BASED_ON--> Claim`、`Decision --CAUSES--> WorkUnit`、`WorkUnit --PRODUCED--> Artifact`、`Artifact --VERIFIED_BY--> Verification`。查询层把 `BASED_ON` 反向解释为原因关系，因此可以同时正确回答 Decision 的后代和 Verification 的祖先。

## v1 合同

字段级合同只存在于本目录的 schema 与 `decision_graph.py`：

- 节点：`Task`、`Decision`、`Claim`、`Source`、`Policy`、`WorkUnit`、`Artifact`、`Verification`。
- 关系：`BASED_ON`、`DERIVED_FROM`、`CAUSES`、`DEPENDS_ON`、`PRODUCED`、`VERIFIED_BY`、`GOVERNED_BY`、`INVALIDATED_BY`、`SUPERSEDES`、`BLOCKED_BY`、`AFFECTS`、`SATISFIES`、`VIOLATES`。
- `Action` 不建立独立节点，因为现有 Execution Adapter 没有稳定的 `action_id`；计划动作保存在 Decision 的结构化 `outcome`。
- `Outcome` 不建立独立节点，因为实际结果仍由 WorkUnit result 与 Verification Gate 结果拥有；先例查询明确区分 `planned_outcome`、WorkUnit/Artifact 规范引用和原样 `verification_results`，不会把计划选择冒充实际结果。

Decision 使用内容稳定的 Graph IR 标识：`namespace + task_ref + decision_key` 决定 `decision_id`，时间只作为元数据。每个 Decision 必须有非空 `basis_refs`、简短公开的 `rationale_summary` 和结构化 `outcome`。任何 `chain_of_thought`、`hidden_reasoning`、`internal_reasoning`、`thinking_trace`、`model_scratchpad`、原始推理 token 或 `model_confidence` 字段都会被递归拒绝。

Managed adapter 不接受模型提交 `task_ref` 或 owner：Task 引用由当前 `workflow_id + run_id` 派生，
WorkUnit 引用再绑定 canonical `work_unit_id`，从而避免跨 workflow/run 的裸 ID 冲突。Task 是当前
Managed Workflow execution 的引用投影，不是第二个 task id 或生命周期。

Decision 的 `active|superseded|invalidated` 是查询结果，不是独立可变生命周期：`SUPERSEDES` 与 `INVALIDATED_BY` 关系决定当前有效性。`SUPERSEDES` 和组合因果关系必须保持有向无环；`AFFECTS` 可表达双向影响。

## 存储与重建

```text
<ARTIFACT_ROOT>/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/decision-graph/
  decision-records.json   # 不可变记录集合；字段级事实源
  graph-index.json        # non_authoritative=true；可删除重建
```

每次 mutation（变更）都要求 active workflow lease、expected workflow revision 和 store digest CAS。写入复用 Task Context 的 anchored descriptor（锚定目录句柄）安全 I/O：POSIX 使用 `dir_fd`/`O_NOFOLLOW`，Windows 使用 verified-parent handle、reparse rejection、named mutex 与 handle-based replace。路径只允许位于 canonical `ARTIFACT_ROOT` 内；Context 不保存大型图、日志或原始证据。

记录按 `record_id` 排序，以 canonical JSON（键排序、紧凑分隔符）序列化。更新除了匹配旧摘要，还必须保持存储身份、让 revision 严格增加、让 `updated_at` 单调不回退，并完整保留全部旧记录，所以持有正确旧摘要也不能回滚或删减不可变记录。投影的 `generated_at` 取自记录时间而非重建时钟；重建会在写入前后复核记录摘要，并在并发更新时有界收敛到最新记录，旧调用方不会成功返回旧投影。删除或损坏 `graph-index.json` 后可重建出相同字节语义。所有记录带 `created_at`，查询接受 `as_of`，为未来 point-in-time（按时间点查看）保留兼容性。

## Python API 与 CLI

稳定内部 API：

```text
record_decision       add_relationship
trace_ancestors       trace_descendants       trace_causal_chain
find_precedents       analyze_impact
validate_store        rebuild_projection
```

Managed Workflow 组合 API 位于 `managed_integration.py`：`activate_managed_decision_trace` 只在实质
Decision 时激活，`capture_managed_decision` 绑定真实 basis 与受其触发的 WorkUnit，
`build_managed_verification_subjects` 从当前 Workflow result 与 Artifact Provenance manifest 派生供 Gate
使用的验证执行对象（verification subjects），`sync_managed_decision_graph` 在 Artifact Provenance / Verification Gate 提交后增量连接结果，
`validate_managed_graph` 复核结构与 canonical reference closure。没有实质 Decision 时返回 no-op，
不创建图文件。

验证先由 host 把上述执行对象交给 Verification Gate；Gate 拥有可复算的验证上下文收据
（verification context receipt，用摘要绑定 Gate 输入）和单项验收收据（acceptance criterion receipt）。
Graph 只在核对这些权威收据、重放 Gate 输入并确认保留证据后建立 `VERIFIED_BY`。Verification 引用同时
保留单项验收状态（criterion status）与整体完成状态（completion status）：前者回答该项
验收结果，后者回答整个任务的完成判定；二者不会被合并，也不会由 Graph 自行升级。

为支持跨进程恢复，适配器调用 Gate owner API 生成严格公开投影的不可变结果收据，并在同一 Workflow
状态锁内重新确认 revision 后发布到当前 workflow/run 的固定 `verification-results/` 目录。随后它通过
Workflow Runtime 的修订号 CAS 附加 `artifact_links`。若收据发布后图或链接提交中断，后续显式
`sync_managed_decision_graph` 会有界扫描该目录、重新校验收据与当前 WorkUnit/Artifact，再幂等补齐关系；
没有后台回调，也没有新的恢复状态。

CLI 是确定性测试与 Managed Workflow 接入入口，不是用户 Skill：

```bash
python3 wuyong-task-wizard/internal-runtime/decision-graph/decision_graph.py record-decision --workflow-state <path> --expected-revision <n> --input <decision.json>
python3 wuyong-task-wizard/internal-runtime/decision-graph/decision_graph.py sync --workflow-state <path> --expected-revision <n> --input <sync.json>
python3 wuyong-task-wizard/internal-runtime/decision-graph/decision_graph.py trace --workflow-state <path> --node-id <id> --direction descendants
python3 wuyong-task-wizard/internal-runtime/decision-graph/decision_graph.py precedents --workflow-state <path> --related-workflow-state <historical-path> --category <category>
python3 wuyong-task-wizard/internal-runtime/decision-graph/decision_graph.py impact --workflow-state <path> --node-id <id>
python3 wuyong-task-wizard/internal-runtime/decision-graph/decision_graph.py validate --workflow-state <path>
python3 wuyong-task-wizard/internal-runtime/decision-graph/decision_graph.py rebuild --workflow-state <path>
```

`record-decision` 只接受候选字段、本地业务事实 ID 与 WorkUnit ID；Task、owner 和规范引用均由适配器解析，调用方不能提交 `task_ref`。`record-decision`、`sync` 与 `validate` 的 `--input` 只接受 Managed Workflow `implementation_root` 内的直接路径；路径逃逸、绝对根外路径、符号链接和 Windows reparse point 都会被拒绝。`register-node` / `link` 仅保留为不接触 Managed 持久化的底层 library/selftest primitive；CLI 明确拒绝用它们修改 Managed Workflow 存储。Repository 与 workflow path adapter 也是内部实现，不属于受支持的 host 写入 API。正常生命周期只能通过 owner-aware 的 `record-decision` 与 `sync` 形成闭环。

先例候选只做 category、task type、affected path、Policy、basis type、Outcome、Verification result、tag 与时间等结构化过滤。Runtime 不生成 embedding（向量表示）或相似度权威；宿主模型若需要，可以在候选生成后做语义重排。

## 验证

```bash
python3 scripts/run_decision_graph_selftest.py
```

自测覆盖 schema、思维过程字段拒绝、端点矩阵、正反因果遍历、影响分层、先例 Outcome、失效/取代、组合环、持久化 CAS、投影损坏/缺失重建、Windows/POSIX 间接路径拒绝，以及各 canonical owner 的引用结构。

可复算的最小闭环示例：

```bash
python3 wuyong-task-wizard/internal-runtime/decision-graph/examples/minimal_closure.py
```
