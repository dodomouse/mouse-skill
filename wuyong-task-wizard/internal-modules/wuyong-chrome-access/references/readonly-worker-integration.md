# Readonly Worker Integration

read-only worker 只能接收：

- `page-observation.json`
- `visible-text-summary.md`
- `download-manifest.json`
- `credential-inspection-redacted.json`

worker 禁止接收：

- raw cookie
- raw token
- authorization header / bearer token
- localStorage raw values
- sessionStorage raw values
- password
- Chrome profile path

worker 派发必须 host-mediated。无可用 spawn driver 时返回 `host_capability_required`，不得恢复旧 worker control plane、tmux pool、broker 或 bridge。

v0.2 起 `start-readonly-worker` 必须在写 request artifact 前递归扫描整个 worker request。`allowed_inputs`、`prompt`、`notes`、`context`、`source_refs`、`artifacts`、`extra_payload` 等字段中出现 raw credential marker 时必须返回 `worker_raw_credential_input_blocked`。只有 `forbidden_inputs` 字段可列出这些禁止项名称。
