# Trusted Command Runner

`assets/runtime/trusted_command_runner.py` 是 Verification Gate 的实际执行锚点。

- runner 必须在受信任宿主进程内亲自以 `subprocess` 执行已准入的 argv。
- runner 采集 stdout/stderr、退出码与超时状态，将输出写入受控 evidence root 并计算 SHA-256。
- runner 将执行记录绑定到仅存在于当前模块实例内的 opaque capability；capability 不可序列化，也不进入 JSON payload、artifact、worker/model 输入或命令子进程。
- Gate 只有在同一受信任宿主会话收到该 capability，且命令、上下文、退出码和 evidence 都匹配时，才可给出 `pass`。
- 裸 `evaluate_verification_gate(payload)`、JSON CLI、环境变量、序列化 receipt、跨进程恢复和跨模块实例复用都没有完成权限；必须重新执行验证。

威胁边界是受信任宿主进程。该机制阻止不受信任 payload、worker、model 和命令子进程伪造执行证据，但不声称抵御已能在同一受信任宿主进程中执行任意 Python 代码的攻击者。
