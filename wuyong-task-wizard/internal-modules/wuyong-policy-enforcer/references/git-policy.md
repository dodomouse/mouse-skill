# Git Policy

不允许 force push。

commit / push 默认 needs_user_decision，除非已有编号确认和 runtime evidence。

创建 PR 永久 `block`，任何授权文本都不能放行。读取或审查既有 PR 不等于创建 PR。

创建新分支只接受从用户当前显式指令派生的 `branch-creation-authorized`；缺少该 token 时
直接 `block`，不得询问用户是否需要创建，也不得以建议、安全替代、Worktree、隔离、
并发、PR 或发布流程暗示创建新分支。

危险 reset、clean 或删除必须 block。
