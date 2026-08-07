# Git Policy

不允许 force push。

## Deterministic argv boundary

Canonical engine 按 shell argv 解析 `git|git.exe`，并在判定子命令前跳过 Git global options
及其分离值或 `option=value` 值。相同判定适用于 chained shell command 和 inline Git alias，
不能通过包装、工作目录参数或别名绕过 force push、危险 reset/clean 等门禁。

force push 的永久阻断覆盖 short/combined short option、`--force`、带值或 lease/include
变体、`push --mirror`，以及强制更新 refspec；push/publish 授权不能放行这些变体。

PR creation 的永久阻断覆盖 `gh pr create`、向 GitHub pulls endpoint 发起写请求的
`gh api`/HTTP/PowerShell API 调用，以及等价 action 名称；读取或审查既有 PR 不受此条误杀。

commit / push 缺少当前用户动作级授权时直接 `block`。file/root CLI 的 serialized JSON 始终不可信：
confirmation text、source/status 和 `user_authorized_actions` 都不能放行 commit / push。普通确认、编号、
runtime evidence 或 publish 授权也不能替代该绑定。只有宿主进程内的 `AuthorizationContext` 可把已核验
canonical action、授权来源和 user-instruction SHA-256 交给 trusted engine API。

创建 PR 永久 `block`，任何授权文本都不能放行。读取或审查既有 PR 不等于创建 PR。

创建新分支只接受从用户当前显式指令派生的 `branch-creation-authorized`；缺少该 token 时
直接 `block`，不得询问用户是否需要创建，也不得以建议、安全替代、Worktree、隔离、
并发、PR 或发布流程暗示创建新分支。

宿主从当前 user-message channel 核验显式创建要求后，只通过进程内 trusted API 传递
`branch_creation_authorized`。switch/checkout/branch/worktree 的创建形式都服从同一门禁；
只读 branch query 和明确的 file checkout 不应被误判为创建分支。

普通 branch switch 需要宿主核验当前用户显式授权，并通过 trusted context 的
`branch_switch_authorized` 传递；serialized confirmation 不能放行。只读 branch query 和明确的 file checkout 保持可用。

危险 reset/clean 与 destructive Git delete 必须 `block`。删除覆盖 branch `-d/-D`、worktree remove、
tag `-d`、remote remove、stash clear 和 push `--delete`；commit、push 或 publish 授权不能放行这些操作。
encoded shell，以及循环或超过确定性展开边界的 Git alias，因无法可靠分类而 fail closed。
