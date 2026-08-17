# Runner Contract

Workflow Runtime 的 Host adapter 只消费已通过 Managed Admission 的结构化 work units。它不生成普通任务计划、不解释角色提示词，也不提供后台控制面。

## Dispatch

每个 Host 报告的 dispatch 必须绑定：

```yaml
assignment_id: required
work_unit_id: required
ownership: required
allowed_paths: required
acceptance: required
verification: required
identity_one_of:
  - runtime_agent_id
  - spawn_call_id
```

`runtime_agent_id|spawn_call_id` 是 Host 报告的 identity reference。Runtime kernel 只校验 strict-XOR、绑定不可更换、同一 runtime identity 单 inflight，以及 worker result 与 assignment/identity 的精确匹配；它不认证 caller provenance，也不把字段存在视为 Host attestation。Host 对 ready work 采用 speed-first safe overlap，只串行真实依赖、共享写冲突或下一步定义所需的前置操作；不要求 work units 完全独立。共享写路径必须串行；没有真实 delegation 能力时回退为当前 agent 串行执行。Worker 不 commit、不 push。

并发容量固定为整个 Wizard task tree 最多 5 个 agents，Main 占 1 个，所有 helper/worker/nested spawn 共用剩余 4 个 slots。Runtime 将 `ready|dispatched|reattached|partial|unknown_outcome|stale` assignment 计为当前 Workflow 内 reservation，并在 CAS 锁内有界补位；Host 的实际 spawn budget 为 `min(packet ready records, 5 - host live task-tree agents)`，必须原子限流。

## Command execution

确定性 execution adapter 使用参数数组和命令白名单，不拼接 shell。结果记录 timeout、process identity、exit code、output captured、output truncated、artifact links 与 outcome certainty，并在写入 Artifact 前脱敏。

`outcome_certainty=unknown` 时必须先 reconciliation，不得直接 replay 或声明成功。

## Evidence

原始命令输出和 result payload 只进入 `ARTIFACT_ROOT`。`CONTEXT_ROOT` 只保存摘要、manifest 与 links。Worker result 是 Verification Gate 的输入，不是完成权威。

## 实现边界

- `workflow_orchestrator.py`：project-local workflow state、CAS、assignment、冲突检查、evidence ledger、resume packet 与 reconciliation；
- `autonomous_loop.py`：固定阈值的 bounded recovery；
- `internal-runtime/foundation`：仓库私有 Host adapter、lease、assignment identity 与 result cache；不会复制可执行代码到项目 `codex_context`；
- `internal-runtime/execution-adapter`：参数级执行、redaction 与 unknown outcome 捕获。

不存在后台 daemon、HTTP server、browser UI、tmux pool、worker launch console、角色式 supervisor 或第二套完成判定。
