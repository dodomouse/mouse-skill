# wuyong-workflow-runtime

`wuyong-workflow-runtime` 是 `wuyong-task-wizard` 按需使用的 Managed Workflow 运行设施。它负责持久化状态、恢复、有界重试、真实委派合同和 Evidence Links，不是普通任务的默认执行方法，也不是新的公开任务入口。

当前版本：`2.3`。

旧根级 readiness checker 已退役，不再由活动文档、test manifest 或总检查调用；唯一活动入口是本模块内的 packaged 2.3 checker。

## 何时启用

以下场景可进入 Managed Workflow：

- 用户显式要求 workflow、bounded loop 或持久化；
- 多阶段长任务需要跨会话恢复；
- 存在多个真实、独立且需要协调的 work units；
- 需要带持久化证据的有界恢复。

普通分析、单个 bugfix、小功能、单模块或文档修改，以及依赖清楚的中等工作使用 Direct Execution。Direct Execution 不进入 Workflow Admission，不创建 workflow state、task number、`codex_context` 或 `codex_artifact`。

## 持久化边界

Managed Workflow 使用：

```text
CONTEXT_ROOT=<IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT=<IMPLEMENTATION_ROOT>/codex_artifact
```

`CONTEXT_ROOT` 只保存摘要、handoff、manifest 和 artifact links。原始日志、trace、测试输出、worker/verifier result、截图、视频和 JSON dump 写入 `ARTIFACT_ROOT`。恢复后的 state、cache 命中、worker 自报或 checkpoint 都不能替代 Verification Gate。

当 admission 返回 `contract-required|full-runtime` 且
`task_persistence_required=true` 时，内部 `wuyong-task-context` provider 维护唯一当前
快照：

```text
<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

首次保存使用 exclusive create；更新必须携带最近成功 save/resume 的 `revision` 和完整
Markdown `digest` 做 CAS。候选经完整校验、flush/fsync 后在 `snapshot/` 内原子替换；
失败保留旧 current，成功后不保留 backup/history。

Direct/non-managed 与 `control-only` 是仅有的成功 no-op，都不加载 task-context、
不创建 snapshot。blocked admission 或 `route-not-ok` 是失败且零写，不能作为成功
no-op 返回。`large-playdown` / `takeover` 等 route 名称本身不等于持久化 admission。
缺少安全 POSIX 文件原语时保存/恢复 fail closed，不 fallback 到用户目录、环境 root 或
check-then-open。

checkpoint context 的四个 `admit-route` 参数是 all-or-none。提供后，bridge 追加 exact
`wuyong-checkpoint-admission/v1`，以 domain-separated canonical JSON SHA-256 绑定
canonical root、project/task、route packet/id、Slice Contract/id、intent 与嵌套
admission v2 decision。checkpoint driver `wuyong-wizard-context-checkpoint/v3` 从
canonical state path、安全重读并验证的 state/admission 自动物化 exact
`wuyong-workflow-checkpoint-binding/v1`，将 workflow/run/slice/status 绑定到
admission digest，再校验这条链及 state path/bytes digest 后生成进程内 receipt。
`--workflow-binding` 仅为可选 exact 一致性审计输入；生产调用方无需手工构造。
实际写入入口是
`wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/wizard_context_checkpoint.py`。
生产调用顺序固定为：bridge 先生成 bound admission，运行时再提供 canonical state
项目相对路径及 bytes SHA-256，最后调用 driver；route、admission、完整 snapshot 是
必需输入，binding 仅可选审计，CAS revision/digest 仅在更新时成对提供。

snapshot 当前写 schema 是 `wuyong-project-task-context/v4`。legacy v3 只允许
resume/list/validate；v3→v4 必须通过新的 v1 admission、driver 自动物化的 binding 和 v3 receipt，
使用 v3 revision + 完整 Markdown digest 做 bound CAS。旧 CLI 或无绑定 direct save
不能续写 v3。v4 没有向下改写合同；回滚时必须保留 v4 快照并恢复或继续部署兼容 v4
读取的代码，禁止使用旧 CLI、旧 schema 或覆盖写将 v4 降级为 v3。

Managed snapshot 引用的 canonical workflow state 项目相对路径固定为：

```text
codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json
```

每次 resume/list/validate 都重新打开并复验该文件：不超过 16 MiB、regular file、
非 symlink、inode revalidation 通过，并对本次读取的 bytes 重算 SHA-256。state
顶层校验 `workflow_id`、`run_id`、`slice_id`；canonical path/bytes digest 还必须与
workflow binding、admission、v4 snapshot 及 receipt 一致。因此跨
project/task/route/slice/workflow/run/state namespace 的重放或替换会在写入前失败并
保持零持久化。

上述 digest 是无密钥 SHA-256，不是签名、HMAC、nonce 或 freshness token。它不能认证
能够整体改写输入并重算 digest 的攻击者，也不承诺单独拒绝同一 exact binding 的旧
packet；当前边界依赖 canonical namespace、安全文件 revalidation、不可持久化 receipt
与 bound CAS。receipt 只是 fail-closed API discipline / accidental-misuse guard，
不是同进程 tamper-resistant capability；任意 Python introspection /
`object.__setattr__` 位于信任边界内。外部真实性需另加可信签名/attestation。

底层运行能力来自 `wuyong-runtime-foundation`：

```text
<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py
```

Runtime Foundation 只提供 runtime core、worktree adapter、真实 delegation contract、agent result cache 和固定 runner primitives，不定义另一套工程方法论。
Workflow Runtime 2.3 的 Linux/Windows self-test 中，agent-result-cache
store/lookup fixture 专门回归 Foundation 结果绑定字段
`run_id/spawn_request_id/work_unit_id/assignment_id/result_reference` 及
`verified_completion=false` 合同。它是 2.3 对 Foundation 结果格式的跨平台兼容检查，
不增加 Supervisor、broker、worker launcher、浏览器或网络控制面。

## 有界恢复

默认恢复预算固定为：

```yaml
max_iterations: 10
same_failure_limit: 3
no_progress_limit: 2
```

每次失败记录 Failure Fingerprint。同一 Failure Fingerprint 达到三次，或连续两轮没有可证明的进展时，停止继续叠加尝试并重新评估前提、环境或架构。

超时、进程中断或结果写入不完整时进入 Unknown Outcome Reconciliation。未确认副作用前不得自动重放非幂等操作；Git、发布、生产、凭据、安全与不可逆操作始终受独立授权边界控制。

恢复、checkpoint 和 reconciliation 只能恢复或解释已有状态，不能生成虚假的成功证据。
workflow runtime 的 `status=closed_done` / `completion_decision=done` 需经过 Verification
Gate 一致性映射；snapshot 只有在 `status=completed|closed`、
`validation.status=pass`、`validation.completion_decision=completed`、
`validation.pending=[]`、`blockers=[]` 且 acceptance matrix 全部为 `pass` 时才可进入
完成终态。

## 真实委派与冲突控制

只允许没有共享写状态或 Owned Paths 冲突的独立 work units 并行。最小合同包含：

```yaml
work_unit_id:
owned_paths:
dependencies:
acceptance:
integration_owner:
spawn_request_id:
assignment_id:
runtime_agent_id_or_spawn_call_id:
status:
result_reference:
```

Foundation `runtime init-run` 生成 `run_id`；持久化的非 dry-run `spawn plan` 生成
`spawn_request_id` 与 `assignment_id`，Workflow 在 bind 前补入
`result_reference`。这五个已登记字段构成 authoritative binding；Workflow 必须原样
复用，不能另行生成或替换 assignment。dispatch 先要求 Foundation bind 成功，再把同一
绑定镜像到 workflow ledger。dry-run 的临时 request identity 不可 bind。

Worker result 必须精确绑定 `run_id`、`spawn_request_id`、`assignment_id`、
`work_unit_id`、`result_reference`，并且 `runtime_agent_id` 与 `spawn_call_id` 严格
二选一。ingest 必须先通过 Foundation CAS，之后才能写 workflow completion 或
agent-result-cache。bind 失败时不得新增 workflow assignment；ingest 失败时保留此前已
绑定的 inflight assignment 供 reconciliation，但不得新增 completion/cache。inflight
期间完全相同的 bind replay 幂等成功；result replay 只有在重放原始 incoming JSON
bytes 时幂等，不能拿加入 `verified_completion`/cache 字段后的规范化存档替代原始输入。
任一字段或 payload mismatch 都 fail closed；未绑定的 legacy inflight/result 同样
fail closed。

`assignment_id` 标识一次委派，严格二选一的 `runtime_agent_id` 或 `spawn_call_id`
证明真实 agent thread。一个 runtime thread 同时只能持有一个 inflight assignment；
终态后仅 `runtime_agent_id` 可以串行复用，`spawn_call_id` 全局唯一、不可复用。Worker
result 只是 Evidence 输入，不能直接宣称 workflow 完成。

宿主没有真实 subagent 能力时，默认：

```yaml
delegation_decision: single_agent_fallback
```

当前 owner 按依赖顺序串行执行，不阻断普通任务，也不伪造 agent 身份。只有用户或 contract 明确设置 `real_parallel_required: true` 时，无法形成或证明至少两个独立、路径无冲突且执行时间重叠的真实 assignments 才返回 `blocked`；单个 Agent 不能满足该字段。

## Evidence Links 与完成规则

每个 Acceptance 必须链接到可检查的真实证据，例如命令、退出码、完整输出、测试报告或原始 artifact：

```yaml
acceptance_evidence:
  - acceptance_id:
    command_ids: []
    evidence_links: []
```

合法完成状态为：

```text
pass | partial | blocked | unverified | waived_by_user
```

只有实际运行并检查了足以证明 Acceptance 的验证，Verification Gate 才能给出 `pass`。测试失败、Build 失败、缺少 Evidence Links、仅有 worker 自报或只有 cache/checkpoint 时都不得标记为完成。Waiver 必须保留用户授权范围，且不是 verified 证据。

## 主要入口

```text
wuyong-workflow-runtime/scripts/workflow_wizard_bridge.py
wuyong-workflow-runtime/scripts/workflow_pattern_compiler.py
wuyong-workflow-runtime/scripts/workflow_orchestrator.py
wuyong-workflow-runtime/scripts/autonomous_dispatcher.py
wuyong-workflow-runtime/scripts/autonomous_loop.py
```

这些脚本只在 Wizard 已完成风险、权限与 runtime admission 判断后使用。它们不得自动 commit、push、merge、delete、force push 或发布。

## 验证

```bash
bash wuyong-workflow-runtime/scripts/self-test.sh
pwsh -File wuyong-workflow-runtime/scripts/self-test.ps1
python3 scripts/run_workflow_runtime_selftest.py
py -3 wuyong-workflow-runtime/scripts/release_readiness.py
python3 test/test_autonomous_loop_runtime.py
python3 test/test_autonomous_workflow_bridge.py
python3 test/test_autonomous_dispatcher.py
```
