---
name: wuyong-chrome-access
description: 根据当前任务通过前台系统自动化控制普通 Chrome，使用当前登录态访问指定 URL，并产出受限页面观察、下载和凭据敏感只读摘要。
---

# wuyong-chrome-access

`wuyong-chrome-access` 是 optional route skill，用于当前任务需要 Chrome 时执行前台、可见、受边界约束的页面访问、页面观察、普通交互、凭据敏感只读检查、文件下载和 read-only worker 派发。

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

- 当前页面操作任务已授权必要的普通浏览器交互；adapter 可以复用现有 Chrome 或按需启动 Chrome。
- 默认模式是 `foreground-readonly`。
- 所有控制都发生在用户可见的前台 Chrome，不做静默后台浏览。
- 不要求 Chrome 以 remote debugging 方式启动。
- 使用 Chrome 当前登录态访问页面，但默认不导出 cookie/token 原文。
- cookie/token 属于 credential-sensitive read-only；允许 presence、metadata、redacted、hash，不允许 raw export。
- 不读取密码框内容。
- Adapter 只接受其真实实现的 `click`、`right-click`、`context-menu`、`double-click`、`type`、`hotkey` primitives，不需要重复确认；`allowed_actions` 仍约束本次 action plan。
- 当前任务明确要求的表单提交、上传、测试消息或测试对象删除，由 Wizard 在 Policy 判断后编译成上述 primitives；adapter 不声明或接受未实现的 semantic action，也不创造第二次确认。
- purchase/payment、生产删除和不可逆外部操作先由统一 Policy 根据当前用户任务授权判断，再编译为 primitives；adapter 还会扫描 primitive 语义，并只消费 Wizard 同进程、canonical Policy 绑定到精确 plan digest 的授权。JSON plan/request 不能自授权；raw credential export 永久阻断。
- 禁止通过浏览器启动 OpenTest/AutoTest 产品页面。
- 文件下载必须经过 explicit download gate，只能来自授权 URL、授权 URL 前缀或授权 domain，并写入 `ARTIFACT_ROOT`。
- read-only worker 只能读取 redacted artifacts、page observations 和 download manifests，不得接收 cookie/token 原文。
- read-only worker request 会在写 artifact 前递归扫描 credential-sensitive raw marker；只有 `forbidden_inputs` 这种禁止项声明允许出现 raw credential 名称。
- 所有 chrome-access raw artifacts 必须写入 `ARTIFACT_ROOT` 或允许的临时目录；不得写入 `codex_context`、`.git`、skill source 或 repo source。
- `capture-visible-text` 是 gated operation：只在 `allowed_actions` 包含 `copy-visible-text` 且 clipboard policy 允许时执行；全文只写 `ARTIFACT_ROOT`，context-safe summary 必须 redacted。
- `download-file` 把 locator 与 before snapshot 注册到当前同进程 trusted registry，manifest 只保存非权威投影；仅在 host-known download roots 中唯一定位该快照后的新文件时自动完成 `finalize-download`。locator 与 exact request 绑定且终止后消费，旧 manifest、同名文件、复用 `access_id`、投影篡改和 replay 都不能恢复 authority。`finalize-download --downloaded-file` 仅是同一 trusted host 调用中的可选 override。文件复制到 `ARTIFACT_ROOT` 后记录 size / sha256；下载与执行分离，不读取正文到 context，不自动执行、上传或解压。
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
8. adapter 定位 downloaded file 后自动执行 `finalize-download`
9. 执行 `run-action-plan`；macOS + AppleScript adapter 和 Windows + PowerShell foreground adapter 会尝试真实前台执行 primitives；语义动作必须先由 Wizard 编译
10. 用户明确要求时执行 `start-readonly-worker`
11. `adapter-capabilities` / `export-observation-summary`
12. closeout summary

## 状态语义

- 平台自动化不可用：返回 `chrome_foreground_access_unavailable` 或 `manual_fallback_required`。
- URL/domain 未授权：返回 `url_not_allowed` / `domain_not_allowed`。
- raw cookie/token export：返回 `raw_credential_export_blocked`。
- password read：返回 `password_read_blocked`。
- 未受限 download：返回 `download_policy_required` / `download_domain_not_allowed`。
- artifact root 不安全：返回 `artifact_root_blocked`。
- 文件导入完成：返回 `download_finalized`。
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
| “只是看一眼页面，不需要边界” | 仍必须有 requested URL/domain 和 foreground mode 约束。 |
| “只是 cookie 名称，顺手给 worker” | worker 只能收到 redacted metadata artifact link，不能收到 credential 原文。 |
| “下载链接就在页面里，直接下” | 下载必须匹配 allowed domains、allowed prefixes 或 explicit download URLs。 |
| “让浏览器后台跑更方便” | 本 skill 只支持用户可见的 foreground Chrome。 |

## 红旗

- 请求 raw cookie/token export。
- 请求读取 password field、localStorage raw value、sessionStorage raw value 或 authorization header。
- 未经当前任务要求的 purchase/payment、生产删除或不可逆外部 action。
- 请求通过浏览器启动 OpenTest/AutoTest 产品页面。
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
python3 scripts/validate_skill_capabilities_source_adapter.py.source
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
```

真实 Chrome E2E 只在 `CHROME_ACCESS_E2E=1` 且用户提供 `CHROME_ACCESS_E2E_URL` 时运行；未设置时必须报告 skipped，不能写 pass。
