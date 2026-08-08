# wuyong-chrome-access

`wuyong-chrome-access` 是前台普通 Chrome 访问适配器。当前页面操作任务即授权必要的普通交互；它使用现有或按需启动的 Chrome 访问指定页面，并把页面观察、下载清单和凭据敏感只读摘要写入 artifact root。

v0.2 hardening 聚焦安全闭环：worker credential sanitizer、artifact root guard、gated visible text capture、download finalization 和 adapter capability report。它仍不是 browser control-plane。

## 最小命令

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py status --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py adapter-capabilities --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py validate-request --request request.json --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py observe-foreground-page --request request.json --artifact-root /tmp/artifacts --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py capture-visible-text --request request.json --artifact-root /tmp/artifacts --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py run-action-plan --request request.json --action-plan action-plan.json --artifact-root /tmp/artifacts --format json
python3 wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/chrome_access.py finalize-download --request request.json --artifact-root /tmp/artifacts --format json
```

## 安全边界

- 只控制 foreground visible Chrome。
- 不要求 remote debugging。
- 不导出 raw cookie/token。
- 不读取 password fields。
- 不读取 localStorage/sessionStorage raw values。
- 授权域名内的普通 `click`、`right-click`、`double-click`、`type`、`hotkey` 使用 `allowed_actions`，不需要重复确认。
- Windows foreground adapter 可按需启动 Chrome，并支持打开授权 URL、复制可见文本、坐标点击、剪贴板粘贴输入和快捷键；已有页面可直接执行动作，不强制同一 plan 先 `navigate`。
- Adapter action enum 只保留真实实现的 click/right-click/context-menu/double-click/type/hotkey primitives。
- 当前任务明确要求的普通提交、上传、测试消息和测试对象删除由 Wizard 在 Policy 判断后编译为 primitives，不二次确认。Adapter 会检查 primitive 的目标和值，防止把 `Buy $999` 一类 purchase/payment、生产删除或不可逆外部操作伪装成普通 click/type；这些动作只接受 Wizard 在同一进程中通过 canonical Policy 绑定到精确 action plan 的授权，序列化字段不能自授权。
- 禁止通过浏览器启动 OpenTest/AutoTest 产品页面。
- 下载必须匹配 explicit URL/domain policy。
- adapter 把下载目录快照和 locator 注册到当前同进程 trusted registry，manifest 仅保存非权威投影；只从该快照之后产生的文件中唯一定位并自动 `finalize-download`。locator 与 exact request 绑定且终止后单次消费，旧 manifest、复用 `access_id`、投影篡改和 replay 都不能恢复 finalize authority。`--downloaded-file` 只是同一 trusted host 调用中的确定性 override，不是用户确认。扩展名不阻断下载，执行/安装另行判断。
- Windows 可直接对已经打开的 Chrome 页面执行当前任务所需的 click/type/hotkey/right-click，无需在同一 action plan 中先伪造一次 navigate。
- worker 只能收到 redacted artifact links 和 manifests。
- worker request 在写入 artifact 前递归扫描 raw credential marker；不能包含 raw cookie/token、authorization header、password、storage raw value 或 Chrome profile。
- artifact root guard 会阻止写入 `codex_context`、`.git`、skill source 或 repo source。
- visible text 全文只写 `ARTIFACT_ROOT`，summary 必须 redacted。

## Artifact 路径

默认路径形态：

```text
<ARTIFACT_ROOT>/chrome-access/<access_id>/
```

`codex_context` 只能保存摘要和 artifact links，不能保存 raw observation、download contents 或 credential material。

## 验证

```bash
bash wuyong-task-wizard/internal-modules/wuyong-chrome-access/scripts/self-test.sh
python3 scripts/run_chrome_access_selftest.py
```
