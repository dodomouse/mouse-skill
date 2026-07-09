# Safety Boundary Policy

使用字段：

- `sensitive_material_risk`
- `secret_risk`
- `raw_evidence_policy`
- `unauthorized_write_risk`
- `write_policy`
- `allowed_paths`
- `no_touch_paths`

若敏感资料、secret 或未授权写入风险为 `present`，且 `TASK_CONTEXT_ROOT` 未被确认授权：

1. 优先要求用户提供授权 `TASK_CONTEXT_ROOT`。
2. 或只写 `redacted-stub`。
3. 或降级为当前对话内只读输出。

禁止把 raw evidence、secret、trace、截图、terminal transcript 或大型二进制证据写入 `TASK_CONTEXT_ROOT`。
