# Foundation runner contract

`wuyong-workflow-runtime` 不再拥有 workflow-specific canonical runner。底层 runner 统一来自 `wuyong-runtime-foundation`。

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
- `auto-host-readonly`：只读 work units 可尝试自动 delegation；host capability unknown 时返回 `host_capability_required`。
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

如果平台不支持 background subprocess，`start` 必须返回 `background_runtime_unsupported`。如果没有真实 auto agent backend，`run-once` / `tick` 必须返回 `auto_agent_driver_required` 或 `host_capability_required`，不得以同会话 role-play 或 checklist 代替 agent evidence。workflow done 仍必须通过 Verification Gate。

## CLI

```bash
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py runtime init-run --slice-contract <slice-contract.json> --artifact-root <ARTIFACT_ROOT> --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py spawn plan --run-id <run_id> --work-units <work-units.json> --driver host-mediated --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py spawn emit-prompts --run-id <run_id> --output-dir <ARTIFACT_ROOT>/aiskill-runtime/runs/<run_id>/prompts --format json
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py primitive plan --contract <primitive-contract.json> --format json
```
