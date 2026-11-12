# Git Policy

force push 与创建 PR 需要当前用户指令分别明确授权；没有对应授权时 `block`。

## Deterministic argv boundary

Canonical engine 按 shell argv 解析 `git|git.exe`，并在判定子命令前跳过 Git global options
及其分离值或 `option=value` 值。相同判定适用于 chained shell command 和 inline Git alias，
不能通过包装、工作目录参数或别名绕过 force push、危险 reset/clean 等门禁。

force push 的授权检查覆盖 short/combined short option、`--force`、带值或 lease/include
变体、`push --mirror`，以及强制更新 refspec；只有 Host 绑定的 `force_push` 动作授权可放行这些变体，普通 push/publish 授权不能替代。

PR creation 的授权检查覆盖 `gh pr create`、向 GitHub pulls endpoint 发起写请求的
`gh api`/HTTP/PowerShell API 调用，以及等价 action 名称；读取或审查既有 PR 不受此条误杀。

commit / push 缺少当前 user message 的动作级授权时直接 `block`。Wizard/Host 只在同一进程把已核验
action、授权来源和 instruction SHA-256 绑定为 `AuthorizationContext`；file/root CLI JSON、caller bool、
task intent、普通确认或 runtime evidence 均不能替代。得到 `allow` 后直接执行被授权的原生 Git 动作，
不为发布另启 Verification、Scope finalization、review/test 或 `safe_commit.py`；Git 失败只报告失败。

创建 PR 只接受 Host 绑定的 `pr_creation` 动作授权；普通 publish、push 或 shell 授权不能替代。
强推授权只涵盖该强推调用；同一命令链中的普通 push 仍需 `push` 授权。
`-c`、`--config-env` 与 inline alias 按各次 Git invocation 解析；配置不传播到同链其他调用。
声明为 `publish` category 的请求还需 `publish` 授权；仅执行强推或创建 PR 时使用 `git`/`shell`
category，避免把动作授权扩张为包发布等其他操作。
上述两项授权都通过同一进程的 `AuthorizationContext` 绑定当前用户指令摘要，不接受 serialized
request 自报授权；它们也不授予 commit、新分支、路径越界或凭据访问权限。读取或审查既有 PR 不等于创建 PR。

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
`block|needs_user_decision`；force push 另按上述动作级授权判定。
encoded shell，以及循环或超过确定性展开边界的 Git alias，因无法可靠分类而 fail closed。
