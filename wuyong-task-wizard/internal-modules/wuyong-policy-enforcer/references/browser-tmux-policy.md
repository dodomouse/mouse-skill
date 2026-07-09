# Browser And Tmux Policy

browser / tmux 操作可能改变外部状态或产生 raw evidence。

在 `$wuyong-task-wizard`、`$wuyong-habit-lite` 或 `$wuyong-habit-full` 生效的任务中，涉及 Chrome / browser 自动化时，默认只能连接已打开的 Chrome，并在该 Chrome 中新建 tab 标签页；不得默认启动新的 Chrome 进程、新用户数据目录或独立 profile。只有已确认已打开的 Chrome 不支持调试连接 / CDP 接入时，才允许新开可调试 Chrome，并必须在 Policy Decision 中记录原因、调试端口、profile / user-data-dir 边界和清理责任。

涉及 browser / Computer Use / GUI 自动化时，默认鼠标动作只能是左键普通点击。右键、secondary click、`perform_secondary_action`、context menu 和桌面热键默认阻断；普通非中断桌面输入必须有当前用户明确要求并通过 Policy Decision 记录后才允许，确认标记必须是 `desktop-input-authorized:<exact-input>`，泛化 `desktop-input-authorized` 不足以放行。`Ctrl+T` / transcript overlay、`Ctrl+C` / `Ctrl+D` / `Ctrl+Z`、`SIGINT`、`CTRL_BREAK_EVENT`、`tmux send-keys` 控制键、`kill` / `taskkill` / `Stop-Process` / `GenerateConsoleCtrlEvent` 等中断或终止信号必须 block。定位不确定时优先使用 DOM / CLI / 只读检查，不得用右键菜单试探。

需要保存日志、截图、trace 或 transcript 时只写 ARTIFACT_ROOT，并在 CONTEXT_ROOT 中写链接摘要。
