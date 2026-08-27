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

commit / push 缺少当前 user message 的动作级授权时直接 `block`。Wizard/Host 只在同一进程把已核验
action、授权来源和 instruction SHA-256 绑定为 `AuthorizationContext`；file/root CLI JSON、caller bool、
task intent、普通确认或 runtime evidence 均不能替代。得到 `allow` 后直接执行被授权的原生 Git 动作，
不为发布另启 Verification、Scope finalization、review/test 或 `safe_commit.py`；Git 失败只报告失败。

创建 PR 永久 `block`，任何授权文本都不能放行。读取或审查既有 PR 不等于创建 PR。

创建新分支只接受从用户当前显式指令派生的 `branch-creation-authorized`；缺少该 token 时
直接 `block`，不得询问用户是否需要创建，也不得以建议、安全替代、Worktree、隔离、
并发、PR 或发布流程暗示创建新分支。

宿主从当前 user-message channel 核验显式创建要求后，只通过进程内 trusted API 传递
`branch_creation_authorized`。switch/checkout/branch/worktree 的创建形式都服从同一门禁；
只读 branch query 和明确的 file checkout 不应被误判为创建分支。

切换已有 branch 是普通本地可逆操作，默认 `allow`；仅当真实 Dirty 内容会被覆盖时由 Git 冲突处理，
不需要额外授权 token 或 receipt。

`git clean -n`、`git reset --soft` 与 `git reset --mixed` 不属于 destructive hard block。会丢失内容的
`reset --hard`、实际 clean 和 destructive Git delete 在当前用户明确要求时才允许，否则
`block|needs_user_decision`；force push 仍永久禁止。
encoded shell，以及循环或超过确定性展开边界的 Git alias，因无法可靠分类而 fail closed。
