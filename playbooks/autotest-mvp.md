# Autotest MVP Playbook

本 playbook 只记录可重复验收边界，不再串联需求整理、接口设计、用例整理或切片规划 Module。
这些普通认知工作由强模型在 Wizard 生命周期内原生完成。

最小闭环：

1. 从真实代码、现有测试结构和复现材料确定一个用户可观察行为。
2. 建立 Scope Lock，保护 Dirty Patch、`no_touch` 和预期写路径。
3. 复用项目原生 runner；没有 runner 时只增加完成该行为验证所需的最小 deterministic harness。
4. 运行真实命令并由 Verification Gate 记录 exit code、oracle、输出完整性、source/test mapping、
   Changed File/Acceptance mapping 与 scope compliance。
5. Raw log、截图或 JSON 仅在 Managed/显式持久化路径写入 Artifact；Direct Execution 不创建
   context/artifact。

MVP 至少满足：命令可重复运行、输入/fixture 明确、有非空行为 oracle、失败信号明确、输出未
截断、范围映射完整。`partial|blocked|unverified|waived_by_user` 不得写成 `pass`。
