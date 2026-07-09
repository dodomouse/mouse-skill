---
name: wuyong-chrome-access
description: 在用户显式授权时，通过前台系统自动化控制普通已打开 Chrome，使用当前登录态访问指定 URL，并产出受限页面观察、下载和凭据敏感只读摘要。
---

# wuyong-chrome-access

`wuyong-chrome-access` 是 optional route skill，用于用户明确要求控制普通已经打开的 Chrome 时，执行前台、可见、受边界约束的页面访问、页面观察、授权域名内普通交互、凭据敏感只读检查、文件下载和 read-only worker 派发。

它不是 public menu item，不改变 `wuyong-task-wizard` 是唯一公开入口，也不新增 wizard 第 7 项菜单。

v0.2 是 hardening 版本：修复 read-only worker credential sanitizer，新增 artifact root guard、gated visible text capture、finalize-download 和 adapter capability report；它不扩大为 browser control-plane，不提供 public HTTP server，不恢复旧 Supervisor browser UI。

## 优先入口

- CLI：`scripts/chrome_access.py`
- 请求 schema：`templates/chrome-access-request.schema.json`
- action plan schema：`templates/chrome-action-plan.schema.json`
- 凭据边界：`references/credential-sensitive-read-policy.md`
- 下载边界：`references/download-policy.md`
- worker 边界：`references/readonly-worker-integration.md`
- 自检：`scripts/self-test.sh`

## 核心约束

- 只能在用户明确授权访问普通已打开 Chrome 页面时启用。
- 默认模式是 `foreground-readonly`。
- 所有控制都发生在用户可见的前台 Chrome，不做静默后台浏览。
- 不要求 Chrome 以 remote debugging 方式启动。
- 使用 Chrome 当前登录态访问页面，但默认不导出 cookie/token 原文。
- cookie/token 属于 credential-sensitive read-only；允许 presence、metadata、redacted、hash，不允许 raw export。
- 不读取密码框内容。
- 授权域名内的普通 `click`、`type`、`hotkey` 由 `allowed_actions` + `requires_user_confirmation=true` 授权；`allow_click` / `allow_type` 只保留兼容，不再作为额外默认限制。
- 不提交、不上传、不购买、不发消息、不删除。
- 文件下载必须经过 explicit download gate，只能来自授权 URL、授权 URL 前缀或授权 domain，并写入 `ARTIFACT_ROOT`。
- read-only worker 只能读取 redacted artifacts、page observations 和 download manifests，不得接收 cookie/token 原文。
- read-only worker request 会在写 artifact 前递归扫描 credential-sensitive raw marker；只有 `forbidden_inputs` 这种禁止项声明允许出现 raw credential 名称。
- 所有 chrome-access raw artifacts 必须写入 `ARTIFACT_ROOT` 或允许的临时目录；不得写入 `codex_context`、`.git`、skill source 或 repo source。
- `capture-visible-text` 是 gated operation：只在 `allowed_actions` 包含 `copy-visible-text` 且 clipboard policy 允许时执行；全文只写 `ARTIFACT_ROOT`，context-safe summary 必须 redacted。
- `finalize-download` 只导入用户确认的 downloaded file，复制到 `ARTIFACT_ROOT` 后记录 size / sha256；不读取正文到 context，不执行、不上传、不解压。
- 不启动 HTTP server、不提供 browser UI、不恢复旧 Supervisor browser UI。
- 不启动旧 worker control plane，不 commit，不 push。
- raw page observation 写入 `ARTIFACT_ROOT`；context 只能写摘要和 artifact links。

## 标准流程

1. `validate-request`
2. `status`
3. `open-url-foreground`
4. `observe-foreground-page`
5. 需要全文可见文本且已授权时执行 `capture-visible-text`
6. 用户明确要求时执行 `inspect-credentials-redacted`
7. 用户明确允许时执行 `download-file`
8. 用户提供 downloaded file path 后执行 `finalize-download`
9. 用户明确授权时执行 `run-action-plan`；macOS + AppleScript adapter 和 Windows + PowerShell foreground adapter 会尝试真实前台执行授权域名内的普通 `click`、`type`、`hotkey`
10. 用户明确要求时执行 `start-readonly-worker`
11. `adapter-capabilities` / `export-observation-summary`
12. closeout summary

## 状态语义

- 平台自动化不可用：返回 `chrome_foreground_access_unavailable` 或 `manual_fallback_required`。
- URL/domain 未授权：返回 `url_not_allowed` / `domain_not_allowed`。
- raw cookie/token export：返回 `raw_credential_export_blocked`。
- password read：返回 `password_read_blocked`。
- 未受限 download：返回 `download_policy_required` / `download_domain_not_allowed`。
- 高风险下载默认返回 `high_risk_download_blocked`。
- artifact root 不安全：返回 `artifact_root_blocked`。
- 用户确认文件导入完成：返回 `download_finalized`。
- 无真实 worker backend：返回 `host_capability_required`，不得伪造 evidence。

## 按需读取

- `references/foreground-control-contract.md`：需要解释前台控制边界时读取。
- `references/platform-adapters.md`：需要判断平台 adapter 或 manual fallback 时读取。
- `references/privacy-and-auth-boundary.md`：涉及登录态、隐私和 artifact 边界时读取。
- `references/credential-sensitive-read-policy.md`：涉及 cookie/token/storage/password 检查时读取。
- `references/allowed-actions.md`：涉及 click/type/hotkey/action plan 时读取。
- `references/download-policy.md`：涉及下载策略时读取。
- `references/readonly-worker-integration.md`：涉及 worker 派发时读取。
- `references/wizard-integration.md`：task-wizard optional route 需要接入时读取。

## 反合理化规则

| 常见跳步理由 | 必须遵守的现实约束 |
| --- | --- |
| “只是看一眼页面，不需要授权” | 仍必须有 requested URL/domain 和 foreground mode 授权。 |
| “只是 cookie 名称，顺手给 worker” | worker 只能收到 redacted metadata artifact link，不能收到 credential 原文。 |
| “下载链接就在页面里，直接下” | 下载必须匹配 allowed domains、allowed prefixes 或 explicit download URLs。 |
| “让浏览器后台跑更方便” | 本 skill 只支持用户可见的 foreground Chrome。 |

## 红旗

- 请求 raw cookie/token export。
- 请求读取 password field、localStorage raw value、sessionStorage raw value 或 authorization header。
- 请求自动提交表单、购买、删除、发消息、上传文件或执行 destructive action。
- 请求未授权 domain / URL prefix。
- 请求把 raw page text、下载内容或 credential 写入 `codex_context`。
- 请求启动 browser UI、public HTTP server、旧 Supervisor/broker/bridge 或 tmux worker pool。

## 验证证据

可以作为 evidence：

- `chrome_access.py` 的结构化 JSON 输出。
- `ARTIFACT_ROOT/chrome-access/<access_id>/` 下的 request、action log、page observation、redacted credential metadata、download manifest 和 worker request packet。
- 自检命令输出。

不能作为 evidence：

- 计划、未执行 checklist、角色扮演、未核验 worker 结论。
- cache/resume/checkpoint/route packet。
- cookie/token/password/localStorage/sessionStorage 原文。

## 交付与验证

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/self-test.sh
python3 scripts/run_chrome_access_selftest.py
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
```

真实 Chrome E2E 只在 `CHROME_ACCESS_E2E=1` 且用户提供 `CHROME_ACCESS_E2E_URL` 时运行；未设置时必须报告 skipped，不能写 pass。
