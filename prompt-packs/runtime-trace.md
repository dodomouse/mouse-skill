# Runtime Trace Prompt Pack

## Purpose

为当前 Wuyong run 生成 runtime trace 和 claim_evidence_map，记录 tools_used、commands_run、files_read、files_written、agent_evidence、route_skill_evidence、policy_decisions 和 verification_evidence，不记录 raw payload。

## Use When

- task wizard 进入真实执行阶段。
- 需要证明 completed / verified / used / satisfied 声明有证据。
- Verification Gate 需要读取 runtime trace summary；仅 managed workflow、resume、publish 或显式 knowledge sync 路径按需交给 closeout-sync。

## Variables

- `GLOBAL_TASK_NO`: {{GLOBAL_TASK_NO}}
- `RUN_ID`: {{RUN_ID}}
- `TURN_ID`: {{TURN_ID}}
- `CONTEXT_ROOT`: {{CONTEXT_ROOT}}
- `ARTIFACT_ROOT`: {{ARTIFACT_ROOT}}
- `CLAIMS`: {{CLAIMS}}

## Prompt

按需启用 `wuyong-runtime-trace`。不要把它作为公开入口，也不要在空白 `$wuyong-task-wizard` 启动时把所有控制 skill 标为 used。

为 `{{GLOBAL_TASK_NO}}` / `{{RUN_ID}}` / `{{TURN_ID}}` 生成 runtime trace：

- Markdown trace summary 只写 `{{CONTEXT_ROOT}}`。
- raw logs、trace payloads、screenshots、terminal transcript 和其他 raw evidence 只链接到 `{{ARTIFACT_ROOT}}`，不得粘贴 payload。
- 对 `{{CLAIMS}}` 中每个 completed / verified / used / satisfied 声明建立 `claim_evidence_map`。
- 没有证据的 claim 标为 `unverified`，不得升级成 completed。
- 工具级校验器：`python3 wuyong-task-wizard/internal-modules/wuyong-runtime-trace/scripts/tool.py validate --trace TRACE.json` 和 `claim-check --trace TRACE.json --claim CLAIM.json`。
- `scripts/tool.py` 必须拒绝 raw payload、secret-like 字符串，以及缺少 evidence 的 completed / verified / used / satisfied claim。
