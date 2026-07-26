# Verification Evidence

本目录保存 Wizard 的确定性 Verification Gate 数据合同。它只描述真实证据与完成判定，不定义独立认知方法或公开 Skill。

核心约束：

- 完成状态只能是 `pass | partial | blocked | unverified | waived_by_user`。
- `pass` 验收项必须绑定由 Runtime Foundation trusted runner 亲自执行的命令、整数退出码、已检查输出和 `command_output` evidence。
- runner 在受信任宿主进程内执行 argv、采集输出、写入 evidence 文件并计算 SHA-256；随后生成仅当前模块实例可用且不可序列化的 opaque capability。
- capability 不进入 payload、artifact、worker/model 输入或命令子进程。Gate 通过非 payload 参数在同一宿主会话消费它。
- 裸 `evaluate_verification_gate(payload)`、JSON CLI、环境变量、序列化 receipt、worker/cache/self-report 和跨进程恢复都没有完成权限，只能重新执行验证。
- Python `bool` 不得作为退出码；`True` 不能与 `1` 等价参与判定。
- 空 `command_results`、无验收矩阵、缺少绑定或缺少 evidence 只能是 `unverified`。
- waiver 必须记录范围、原因和 `authorized_by=user`；含 waiver 的结果不得改写成 `pass`。

威胁边界是受信任宿主进程；本机制不声称抵御已能在该进程内执行任意 Python 代码的攻击者。

`scripts/verification_gate.py` 是判定实现；本目录中的 schema/template 是持久化数据合同。持久化数据本身不携带 live capability，不能单独证明 `pass`。
