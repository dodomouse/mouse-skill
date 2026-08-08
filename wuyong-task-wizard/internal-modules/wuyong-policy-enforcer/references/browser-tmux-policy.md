# Browser And Tmux Policy

browser / tmux 操作可能改变外部状态或产生 raw evidence。

在当前浏览器任务中，Agent 可复用已有 Chrome，或按任务需要启动正常 Chrome / 独立调试 profile。
profile 边界和清理责任必须记录，raw cookie/token/password/profile 不得导出。禁止通过浏览器启动
OpenTest / AutoTest 产品页面。

完成当前任务所需的 click、right-click、double-click、context menu、typing、copy/paste、scroll、
tab navigation 和 hotkey 默认 `allow`，不需要 exact-input token，也不输出空的 desktop/GUI risk
兼容字段。购买、支付、production mutation 或不可逆外部动作仍按真实动作风险要求当前用户指令。
进程生命周期与 ownership 由 Execution Adapter 管理，不进入 Policy serialized request 或判定输入。

需要保存日志、截图、trace 或 transcript 时只写 ARTIFACT_ROOT，并在 CONTEXT_ROOT 中写链接摘要。
