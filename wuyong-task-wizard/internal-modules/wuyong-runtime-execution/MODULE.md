---
name: wuyong-runtime-execution
description: 执行 workflow-runtime work_unit，并采集真实 system evidence。
---

# wuyong-runtime-execution

`wuyong-runtime-execution` 是 aiskill 的执行层 skill。它只负责执行 `wuyong-workflow-runtime` 已经物化出的 `work_unit`，采集真实系统状态和 evidence，然后把结构化结果交回 workflow-runtime、observer 和 Verification Gate。

它不是新的公开入口，不替换 `wuyong-task-wizard`、`wuyong-workflow-runtime`、`wuyong-habit`、`wuyong-loop-task` 或 runtime foundation。

## 优先入口

- CLI：`scripts/executor.py`
- Python bridge：`scripts/aiskill/runtime_bridge.py`
- TypeScript adapter contract：`scripts/adapter.ts`
- 输入模板：`templates/work-unit.schema.json`
- 结果模板：`templates/runtime-execution-result.schema.json`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 核心约束

- 只在 wizard / workflow-runtime 已经给出 active Slice Contract、Policy Decision、allowed paths、no-touch 和 verification boundary 后执行。
- 输入必须是 workflow-runtime 产生或批准的 `work_unit`，至少包含 `id` 或 `work_unit_id`、`action`、`target` 和 `params`。
- 执行必须调用 `aiskill.runtime_bridge.execute(work_unit)`；不得绕过 bridge 直接伪造结果。
- 支持的 action：`start_process`、`stop_process`、`execute_command`、`trigger_workflow`、`call_api`、`observe_ui`、`observe_backend`、`collect_logs`。
- 命令、API 响应、日志和状态快照等 raw evidence 必须写入 work unit 显式传入的 `params.artifact_root` 或 CLI `--artifact-root`；artifact root 必须位于 `<IMPLEMENTATION_ROOT>/codex_artifact` 或系统临时目录自检路径下，越界必须 `blocked`。环境变量 `ARTIFACT_ROOT` 不作为默认 fallback。
- `cwd` 必须位于 `implementation_root` 或显式 `allowed_paths` 内；`state_files`、`state_paths`、`log_paths` 和 `pid_file` 读取 / 写入必须遵守 `allowed_paths` / `no_touch_paths`。
- URL action 默认要求 `allowed_domains`；过宽域名如 `com`、`net`、`org`、公共托管后缀等默认 `blocked`，必须显式 `allow_broad_domain=true` 且 Policy Decision 批准 `allow_broad_domain` 才能放行；localhost / private network 必须显式 `allow_localhost` / `allow_private_network`。
- `params.env` 默认不得注入 token、secret、password、cookie、API key 等敏感变量；需要额外变量时应使用 `env_allowlist`。
- `allow_shell`、`allow_broad_domain`、`allow_localhost`、`allow_private_network`、`allow_sensitive_env`、`allow_sensitive_headers`、`allow_cwd_outside_boundary`、`allow_redacted_preview` 和 `inherit_env=full` 等绕过字段必须有 approved Policy Decision，并且 `approved_capabilities` 必须显式列出对应 capability；只有 `policy_decision_status=approved` 不能默认放行全部绕过。`*` 和 `runtime_execution_bypass` 不作为 runtime-execution 通用放行 capability。
- `start_process`、`stop_process` 和直接 `pid` 停止进程必须显式 Policy Decision；`execute_command` 的非 readonly `execution_risk` 必须由对应 capability 或 `execute_command_non_readonly` 批准。
- `call_api`、URL 型 `observe_ui` / `observe_backend` / `trigger_workflow` 的 `GET` / `HEAD` 且无 body 请求默认可按 URL policy 执行；非 `GET` / `HEAD` 或携带 body 的请求必须由 Policy Decision 批准 `call_api_mutating`。
- `call_api` 默认最多读取 `max_response_bytes` 字节，未设置时使用实现默认值；超出上限时只写 partial body artifact 并返回 `response_too_large`。URL 请求已发起但未收到 HTTP response 时，`observation.api_response` 必须写入 `transport_attempted=true` 和 `http_response_received=false`；收到 HTTP response 时二者分别为 `true` / `true`。
- API URL 写入 artifact metadata、`state_change` 或 `observation.api_response` 前必须脱敏：去掉 URL userinfo，并对 token、secret、password、code、session、auth 等 query / fragment 内容做 redaction。
- `observe_backend` 推荐使用受 `allowed_paths` / `no_touch_paths` 保护的 `pid_file`；`pid_file` 必须声明 `pid_file_source=runtime_execution_start_process`，直接 `pid` 探测必须由 Policy Decision 批准 `observe_backend_by_pid`。
- stdout / stderr 默认只返回 artifact 路径、字节数和 sha256；不得把 raw preview 放入 result / Markdown context。只有显式 `allow_redacted_preview=true` 且 Policy Decision 批准 `allow_redacted_preview` 时才允许返回脱敏 preview。
- command / process metadata artifact 只能写入脱敏后的 command，并标记 `raw_command_in_artifact=false`；token、secret、password、API key、Bearer、GitHub token、OpenAI-like key、AWS key、JWT-looking 字符串等不得以 raw command 形式写入 artifact。
- API request headers 使用 marker-based 敏感检查；`Authorization`、`Cookie`、token、secret、API key、session、private-token 等 header 默认 blocked，除非 Policy Decision 批准 `allow_sensitive_headers`。API response headers 进入 result 前也必须按同样规则脱敏。
- `collect_logs.max_bytes` 必须是正整数；非法值返回结构化 `invalid_max_bytes`，不得绕到全局异常。
- 缺少 artifact root、缺少命令/API URL、action 不支持或越过边界时，返回 `blocked` / `unsupported`；不能 mock、simulate 或 self-judge success。
- CLI 默认兼容结构化 result 管线；需要 shell / CI 失败即非零时，使用 `--strict-exit`。
- 成功只表示 runtime execution occurred；最终完成仍必须由独立 verifier / Verification Gate 判定。

## 标准流程

1. 接收 workflow-runtime 输出的 `work_unit`。
2. 使用 `scripts/executor.py execute-work-unit --work-unit <path> --artifact-root <ARTIFACT_ROOT>/runtime-execution/<execution_id>`。
3. `executor.py` 调用 `aiskill.runtime_bridge.execute(work_unit)`。
4. bridge 执行真实系统动作：进程、命令、API、workflow trigger 或只读 observation。
5. bridge 采集 `backend_state`、`frontend_state`、`electron_state`、`logs`、`api_response` 和 `process_state`。
6. bridge 返回 `success`、`state_change`、`observation`、`evidence`、`execution_claim=executed|not_executed`。
7. workflow-runtime 将结果交给 verifier / Verification Gate；没有独立验证不得声明 done。

## Work Unit Contract

```json
{
  "id": "wu-execute-001",
  "action": "execute_command",
  "target": "backend process",
  "allowed_paths": ["path/to"],
  "no_touch_paths": ["path/to/no-touch"],
  "params": {
    "command": ["python3", "-c", "print('ok')"],
    "cwd": ".",
    "artifact_root": "codex_artifact/runtime-execution/wu-execute-001",
    "allowed_paths": ["path/to"],
    "no_touch_paths": ["path/to/no-touch"],
    "state_files": ["path/to/state.file"],
    "timeout_seconds": 30
  }
}
```

## 反合理化规则

| 常见跳步理由 | 必须遵守的现实约束 |
| --- | --- |
| “测试跑过了，说明执行过了” | test 不是 runtime execution；结果必须包含 `execution_claim=executed` 和真实 system evidence。 |
| “日志里看起来成功” | log 不是 state change；必须有 process/API/UI/backend observation 或 state file diff。 |
| “执行器可以先返回 planned” | planned 不是 executed；只能写 `not_executed` / `blocked` / `unverified`。 |
| “当前 action 还没实现，先模拟” | 不支持就返回 `unsupported_action`，不得 simulate。 |

## 红旗

- 结果缺少 `execution_claim`、`state_change` 或 `evidence.artifacts`。
- `success=true` 但没有 process/API/UI/backend observation。
- raw logs 被粘进 Markdown context。
- action 使用 shell string 且未显式允许。
- worker 自己判断 `verified=true` 或 `done=true`。

## 验证证据

可作为 runtime execution evidence：

- bridge 写入 artifact root 的 stdout / stderr / response / log tail / state snapshot。
- `process_state` 中的 pid、returncode、alive 状态或停止结果。
- `api_response` 中的 HTTP status、headers 摘要和 response artifact。
- `state_files` 执行前后 sha256 / size / exists 变化。

不能作为完成 evidence：

- 计划、route packet、同会话角色扮演、未执行 checklist。
- cache hit、prompt packet、worker 自评。
- 只有日志、没有 state change 或 observation 的结果。

## 按需读取

- `templates/work-unit.schema.json`：需要校验 work unit 输入字段时读取。
- `templates/runtime-execution-result.schema.json`：需要校验 execution result 输出字段时读取。
- `scripts/adapter.ts`：需要把 TypeScript host adapter 映射到 Python bridge contract 时读取。

## 交付与验证

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-runtime-execution/scripts/self-test.sh
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
```

判定：

- `done` 只允许在 execution occurred、system state changed、observation captured 且独立 Verification Gate 通过后声明。
- 缺少真实执行 evidence 时最多 `unverified`。
- 缺少 artifact root、权限或必填输入时为 `blocked`。
- action 未实现时为 `partial` / `unsupported`，不得写 pass。
