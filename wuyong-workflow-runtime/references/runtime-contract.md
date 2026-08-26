# Workflow Runtime Contract

本合同只在 Wizard 完成 Managed Admission 后存在。Direct Execution 不创建合同、任务编号或运行时状态；宿主原生 temporary subagents 也不会单独触发本合同或持久化。

## 合同边界

当前合同必须包含：

```yaml
workflow_id:
admission_id:
primary_goal:
primary_output:
allowed_reads: []
allowed_writes: []
allowed_files: []
no_touch: []
work_units: []
```

恢复阈值是 advisory signals；发布策略保持确定性：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
threshold_semantics: advisory-recovery-signals
user_iteration_budget: null
auto_commit_policy: forbidden
auto_push_policy: forbidden
```

只有 `user_iteration_budget` 或其他用户显式 budget 才是硬预算。`10/3/2` 分别触发 summarize-and-continue、change-hypothesis 和 replan/gather-evidence，不构成普通本地工程任务的终止条件。

Managed admission 物化并持久化实际 budget envelope：已绑定真实用户授权的预算为 `user_explicit/hard_stop/budget_exhausted`，宿主安全默认预算为 `host_safety_default/pause_replan/replan_required`。默认时间由 runtime 内部读取真实 UTC；admission/CLI JSON 不能提供 Host 时钟，未绑定授权的 caller envelope 降为宿主安全默认。resume 复用原 envelope，Direct Execution 不创建它。

每个 `work_units[]` 必须包含：

```yaml
work_unit_id:
depends_on: []
allowed_paths: []
acceptance:
verification:
ownership:
budget:
resource_class:
```

模型提供 work units；Runtime 只校验依赖、路径、`no_touch`、验收、验证、ownership 与 budget。Host 应并行启动可安全重叠且 ready 的 work units，仅沿真实依赖边、共享写冲突或定义下一步所必需的前置结果串行；共享写路径必须串行。

## Assignment 与结果

`prepare-worker-dispatch` 输出结构化 dispatch record：

```yaml
workflow_id:
run_id:
work_unit_id:
assignment_id:
depends_on: []
allowed_paths: []
acceptance:
verification:
ownership:
budget:
worker_commit_allowed: false
worker_push_allowed: false
```

Host delegation packet 使用下列 speed-first advisory，并保留确定性安全边界：

```yaml
parallelism_objective: minimize_wall_clock_time
parallelize_safe_overlap: true
max_concurrent_agents_including_main: 5
main_agent_slots: 1
max_concurrent_workers: 4
nested_spawn_counts_toward_limit: true
serialize_only_when_required: true
shared_write_paths_require_serialization: true
```

依赖只阻塞真正依赖该结果的 downstream work；其它 ready work 不因局部依赖形成全局 barrier。

Host 报告派发后，必须通过 `record-worker-assignment-event` 把且仅把一个 `runtime_agent_id` 或 `spawn_call_id` identity reference 绑定到该 assignment。Runtime 不认证 caller provenance，也不把该引用视为 Host attestation；引用绑定不可变。结果 ingest 使用 CAS；assignment、identity、路径或 Artifact 绑定不一致时 fail closed。

`record-worker-assignment-event` enforces explicit transitions: `ready -> dispatched`,
`dispatched|reattached -> failed|cancelled|stale`, `stale -> reattached|cleaned`,
and `failed|cancelled -> cleaned`. Only result ingestion may record `completed`;
terminal or result-bound assignments cannot be reopened or overwrite their result.
A `partial` result remains bound to the same assignment and immutable worker
identity. It may be replaced exactly by a later terminal result (or by an
`unknown_outcome` that requires reconciliation); another `partial` update and
all attempts to replace a terminal result fail closed. Result input JSON is read
through a descriptor-bound snapshot inside `runtime_root`, with path identity
revalidated after the read.

All admission and work-unit paths are repository-relative POSIX paths. `.` is the
repository-root compatibility value; `./x` and `x/` canonicalize to `x`.
Absolute, UNC, drive-prefixed, URI-like, backslash, NUL, and traversal paths fail closed.

`unknown_outcome` 必须携带 process identity，并先通过 reconciliation 对账；不得直接重派或声明成功。

## Persistence

Workflow state 位于项目内 `ARTIFACT_ROOT/aiskill-runtime`。状态写入使用 canonical path、锁、atomic replace、revision CAS、digest 与 Artifact integrity 检查。Task Context 负责跨会话 canonical snapshot；Workflow Runtime 只保存 snapshot binding，不建立第二套恢复状态机。

`lease` 是 workflow-state schema 的 required 字段。load/mutation 要求 active、未过期、
identity/root 一致且 timestamp 单调；missing/malformed/expired/released 均拒绝。过期或已释放
状态只能通过独立的 `reacquire-lease --expected-revision` 在 canonical lock 内重新获取，新 lease
重新绑定 workflow/run/root，普通 save 不会补建或复活 lease。

The canonical sibling lock is `workflow-state.json.update.lock`. Acquisition is
non-blocking with a 30-second bound and validates descriptor/path identity,
single-link ownership, POSIX owner/mode, and symlink/reparse rejection before
and after acquisition. A failed acquisition never attempts an unlock. CLI lock
contention reports the stable `workflow_state_lock_timeout` error code and does
not mutate canonical state.

Task Context v1/v4 的内部 checkpoint compatibility projection 仍可能包含 `slice_id` 与 `slice_contract_sha256`。这些字段只用于读取既有 CAS/digest 合同，不是当前 Workflow route、公开接口或 work-unit 生成输入。

## 完成权威

Workflow state、assignment result、checkpoint、cache 或 bounded-recovery stop 都不是完成证据。只有 Verification Gate 可以给出 `pass`；其他状态保持 `partial|blocked|unverified|waived_by_user` 的真实语义。
