# Platform Adapters

支持 adapter 名称：

- `macos-applescript`
- `windows-ui-automation`
- `linux-xdotool-or-atspi`
- `manual-fallback`

adapter 只能做前台动作：激活 Chrome、导航、等待、复制可见文本、授权域名内普通点击/输入/快捷键、请求截图或触发明确下载。不能读取 Chrome profile、Cookies database、Keychain、DPAPI、Network headers、authorization header 或 storage raw values。

v0.2 `adapter-capabilities` 必须明确报告每项能力是 `implemented`、`foreground-assisted`、`manual-fallback`、`blocked-by-default`、`redacted-only` 或 `unsupported`。报告不得声明 public HTTP server、browser UI 或 browser control-plane。

当前确定性实现边界：

- macOS + `osascript`：可尝试 foreground open URL、title/url observation、gated visible text capture，以及授权域名内普通 `click`、`type`、`hotkey`；需要系统自动化权限和用户可见 Chrome。
- Windows + PowerShell foreground adapter：可尝试在已运行 Chrome 中 foreground open URL、gated visible text capture、显式坐标 `click`、clipboard paste `type` 和安全 `hotkey`。Windows 不读取 Chrome profile、cookie、storage、DPAPI 或 network headers；由于不读取当前 tab URL，交互动作必须在同一个 action plan 内先执行授权 `navigate`。
- Linux：默认 marker / manual fallback，不要求真实 Chrome，也不引入 Selenium、Playwright 或 pyautogui。
- 所有平台：credential inspection 保持 redacted-only / unsupported，不读取 raw cookie/token/storage/password。
