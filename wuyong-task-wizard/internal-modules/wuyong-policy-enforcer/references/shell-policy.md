# Shell Policy

shell 命令按风险分为 readonly、local validation、write/process-changing、destructive。

`target_paths` 是不可信请求中的待核验声明，不是授权。canonical engine 必须从命令参数解析
destructive target，并要求解析出的 canonical target 集合与 `target_paths` 精确相等。

destructive shell 使用以下确定性三态：

- 文件系统 root、用户 home 等 broad target，无法确定 target，或命令 target 与 `target_paths`
  不一致时 `block`；
- target 可确定、非 broad、满足 allowed/no-touch 路径检查，但没有 Host 授权时
  `needs_user_decision`；
- 只有同进程 Host `AuthorizationContext` 同时授权 `shell`、绑定当前 instruction digest、
  `destructive_target_paths` 与命令 target 集合精确相等，且每个 target 都位于
  `destructive_scope_paths` 内时才 `allow`；绑定缺失或不匹配时 `block`。

即使 scoped destructive shell 获得 `allow`，它仍是 destructive，`safe_command` 必须为
`false`。serialized request 中的 confirmation、authorization source、target/scope 或仿造的
context 都没有授权力。普通仓库内 write、test、build、lint、typecheck 和 codegen 默认 `allow`。
进程生命周期与 ownership 由 Execution Adapter 管理，不进入 Policy serialized request 或判定输入。
只有 broad/unknown destructive target 或真实仓库外/不可逆动作才提升风险。
