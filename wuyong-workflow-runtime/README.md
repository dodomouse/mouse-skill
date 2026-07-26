# wuyong-workflow-runtime

`wuyong-workflow-runtime` 是 `wuyong-task-wizard` 按需使用的 Managed Workflow 运行设施。它负责持久化状态、恢复、有界重试、真实委派合同和 Evidence Links，不是普通任务的默认执行方法，也不是新的公开任务入口。

当前版本：`2.1`。

旧根级 readiness checker 已退役，不再由活动文档、test manifest 或总检查调用；唯一活动入口是本模块内的 packaged 2.1 checker。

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

底层运行能力来自 `wuyong-runtime-foundation`：

```text
<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py
```

Runtime Foundation 只提供 runtime core、worktree adapter、真实 delegation contract、agent result cache 和固定 runner primitives，不定义另一套工程方法论。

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

## 真实委派与冲突控制

只允许没有共享写状态或 Owned Paths 冲突的独立 work units 并行。最小合同包含：

```yaml
work_unit_id:
owned_paths:
dependencies:
acceptance:
integration_owner:
assignment_id:
runtime_agent_id_or_spawn_call_id:
status:
result_reference:
```

`assignment_id` 标识一次委派，`runtime_agent_id` 或 `spawn_call_id` 证明真实 agent thread。一个 runtime thread 同时只能持有一个 inflight assignment；终态后可以串行复用。Worker result 只是 Evidence 输入，不能直接宣称 workflow 完成。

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
