# Foundation runner contract

`wuyong-workflow-runtime` 不再拥有 workflow-specific canonical runner。底层 runner 统一来自 `wuyong-runtime-foundation`。

`scripts/autonomous_host_runner.py` 是一个更窄的例外：它不是 work-unit/foundation runner，只是 autonomous recovery 的前台 verification telemetry producer。它只接受 admission 已规范化的单一 argv-array `verification_command`；`implementation_root`、位于其内的 canonical `execution_cwd`、绝对 `verification_executable_path` 及 executable SHA-256 同时进入 admission root。CLI 的 `--cwd` 只可作为相等断言，不能覆盖 admission；runner 在执行前和签发前复验 executable digest。test/usage receipt 与 Verification Gate command result 都绑定 cwd、executable path/hash、argv、returncode、timeout、status 与 test receipt SHA。

Verification command result 的稳定字段为：

```yaml
returncode: 0
output_captured: true
output_truncated: false
oracle_type: output_contains | json_equals
oracle_status: pass | fail | unverified
```

`output_captured` 只证明 runner 捕获并绑定了完整输出 evidence，不等于输出已通过语义检查。
`oracle_status=pass` 必须来自已知测试框架的确定性解析器、结构化 Build/Lint/Test 结果、
同进程 Host Verifier 对输出摘要及其 hash 的确认，或明确的后置条件检查。输出截断、
parser 不可用或无法确认命令确实覆盖验收目标时必须使用 `unverified`；不得恢复把
“已捕获”误称为“已检查”的旧字段，也不得用写出输出文件代替 oracle 判断。

进程树统一经 `wuyong-task-wizard/scripts/wuyong_process_containment.py`：Windows 使用匿名 kill-on-close Job Object 与 `python -I -S -B` 受信 stdin-handshake wrapper，先完成 `AssignProcessToJobObject` + `IsProcessInJob` 验证再发送目标 argv；不能建立 nested Job 时 fail closed。leader 正常退出、非零退出、timeout 或协议失败都会 `TerminateJobObject`、确认 `ActiveProcesses=0` 后返回。POSIX 使用独立 session/process group，并在所有返回路径 `killpg`；它能清理同组 descendants，但不能冒充阻止恶意 `setsid()` 的 kernel sandbox。该差异不改变 CLI-Anything production sandbox 仍为 `host_capability_required` 的结论。

producer 强制 relative timeout + absolute UTC cancellation boundary，分别记录 cancellation、process termination 与 evidence completion；过线终止只可作为 pre-deadline cancellation 后的 `unknown_outcome`，不能成为完成候选。它不启动 agent、不执行 maker edit、不后台驻留、不 commit/push。当前没有受信 workspace diff provider，所以 behavior-write 在 pre-exec 阶段固定阻断；caller 自造 diff artifact 不能成为 runner-signed actual diff。

state/dispatcher 只配置 `WUYONG_RUNNER_TELEMETRY_PUBLIC_KEY=rsa-v1:<n-hex>:<e-hex>`。producer 独占 `WUYONG_RUNNER_TELEMETRY_AUTHORITY_KEY=rsa-v1:<n-hex>:<e-hex>:<d-hex>`，且 producer 环境中必须没有 `WUYONG_AUTONOMOUS_AUTHORITY_KEY`。RSA 模数至少 2048 位，签名为 PKCS#1 v1.5 + SHA-256，完全使用 Python 标准库验证，不引入隐式 pip 依赖。

producer 对 stdout/stderr 边读边写并限制 artifact 大小，receipt 明示 captured/total/limit/truncated。它不能测量整个 attempt 的模型 token/cost，因此写 `unavailable`，loop 记录后终止为 `blocked`；这只能证明 runner 可用和 command result 真实，不能宣称完整 autonomous loop 已可成功收口。

v0.3 的 `scripts/workflow_orchestrator.py` 是 workflow orchestration helper，不是底层 runner。它负责读取 Workflow Runtime Contract、生成 workflow state、调用 foundation CLI、生成 host-mediated prompt packets、汇总 verifier / synthesis / closeout；spawn driver、cache、worktree adapter 和 primitive engine 仍由 foundation 提供。

project-local foundation code root 固定为：

```text
<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/
```

foundation artifact root：

```text
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/
```

## Root Layout

```text
CONTEXT_ROOT = <IMPLEMENTATION_ROOT>/codex_context
ARTIFACT_ROOT = <IMPLEMENTATION_ROOT>/codex_artifact
RUNTIME_FOUNDATION_CODE_ROOT = <CONTEXT_ROOT>/wuyong-runtime-foundation
RUNTIME_FOUNDATION_ARTIFACT_ROOT = <ARTIFACT_ROOT>/aiskill-runtime
```

`IMPLEMENTATION_ROOT` 必须来自 Root Layout Detection / task-wizard runtime root resolution。默认推导为当前业务工程根目录；不得把 aiskill skill 源码仓库误当成业务工程，除非当前任务目标就是维护 aiskill 仓库自身。

## Runtime Code Root Contents

```text
<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/
├── README.md
├── VERSION
├── runtime.policy.json
├── foundationctl.py
├── runtime_core.py
├── spawn_driver.py
├── worktree_adapter.py
├── agent_result_cache.py
├── runner_primitives.py
├── schemas/
├── templates/
├── selftests/
```

这里允许放 deterministic runner code、schema、模板、context-safe manifest、简短 README 和自检夹具。

这里不得放 raw worker transcript、raw command log、raw test output、raw evidence、截图、二进制证据或长 JSON dump。

## Drivers

- `dry-run`：只生成 prompt packets 和 state transition，不执行 subagents。
- `host-mediated`：foundation 生成 prompt packets；主 Codex / host 用真实 subagent delegation 执行；foundation 负责 ingest 和 state transition。
- `auto-host-readonly`：只读 work units 可尝试自动 delegation；host capability unknown 时由 Wizard 默认归一化为 `single_agent_fallback`，只有 `real_parallel_required=true` 且无法形成或证明至少两个不同 assignment/runtime identity、依赖独立、路径无冲突且执行区间重叠的真实委派时才阻断。单个 Agent 不满足。
- `command-template-gated`：只在 artifact-root policy allowlist 中配置安全 argv template、timeout、expected result path 和 result schema 后可用；默认不启用。
- `host-mediated-gated`：写任务默认 gated。
- `external-agent-driver-gated`：第一版 blocked_by_default。不得默认调用 `codex exec`、OpenAI API、shell worker、tmux、worktree、broker 或 Supervisor。

## v1.1 Project-Local Workflowd

`workflowd.py` 是 project-local background workflow runtime，只服务当前 implementation root。它推进 workflow state machine、auto-readonly worker prompts、verifier prompts、ref matrix workers 和 loop iteration workers；它不是 foundation runner，也不是旧 Supervisor / broker / bridge / worktree scheduler。

workflowd artifacts 固定在 artifact root：

```text
<ARTIFACT_ROOT>/aiskill-runtime/workflowd/workflowd-state.json
<ARTIFACT_ROOT>/aiskill-runtime/workflowd/workflowd.lock
<ARTIFACT_ROOT>/aiskill-runtime/workflowd/workflowd.pid
<ARTIFACT_ROOT>/aiskill-runtime/workflowd/agent-driver-policy.json
```

workflowd 不提供 HTTP server、browser UI、tmux worker pool、worker launch console、commit、push、force push 或任意文件写入口。raw worker result、raw logs 和 schema validation evidence 仍只能进入 ARTIFACT_ROOT，不得写入 `codex_context` 或 Markdown-only context。

如果平台不支持 background subprocess，`start` 必须返回 `background_runtime_unsupported`。如果没有真实 auto agent backend，底层 driver 可以返回 `auto_agent_driver_required` 或 `host_capability_required`，但 Wizard 默认将其归一化为 `single_agent_fallback` 并由当前 owner 串行执行；仅 `real_parallel_required=true` 时阻断。不得以同会话 role-play 或 checklist 代替 agent evidence。workflow done 仍必须通过 Verification Gate。

## CLI

```bash
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py runtime init-run --slice-contract <slice-contract.json> --artifact-root <ARTIFACT_ROOT> --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py spawn plan --run-id <run_id> --work-units <work-units.json> --driver host-mediated --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py spawn emit-prompts --run-id <run_id> --output-dir <ARTIFACT_ROOT>/aiskill-runtime/runs/<run_id>/prompts --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py primitive plan --contract <primitive-contract.json> --format json
```
