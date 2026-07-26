# Task Wizard Selftest

入口：

```bash
python3 scripts/run_task_wizard_selftest.py
```

该 deterministic selftest 不调用 LLM、不访问真实项目，也不创建 `CONTEXT_ROOT` 或 `ARTIFACT_ROOT`。它检查强模型合同：

- 最低设计目标为 GPT-5.6 Sol 及更强模型；
- 唯一公开入口执行 no-menu Instruction Analysis，普通任务默认 Direct Execution；
- 分析、内部计划、普通实现和普通自审由原生模型连续完成，不拆成独立认知 Skill；
- Bug 先建立可信失败信号并定位根因，协议、算法、状态机和高风险逻辑按风险测试；
- 只有高风险 Diff 或用户明确要求时触发独立 Review，Review 不能替代 Verification Gate；
- 工程动词授权当前仓库内的相关修改和测试，不重复确认；
- 已移除的外部方法请求只做 Legacy Normalization，`external_provider_called: false`；
- 普通任务不强制计划、Workflow Admission、task number 或 runtime artifact；
- Managed Workflow 仅用于显式 workflow/loop、长任务、恢复或真实独立 Work Unit；
- 无真实 Subagent 能力时自动降级为单 Agent，除非用户明确要求真实并行；
- 高风险仓库外写入、生产、凭据、不可逆迁移和未授权发布动作仍会询问或阻断；
- Verification Gate 只接受实际命令、完整输出、exit code 与 Acceptance Evidence。

测试会读取 Task Wizard SKILL、prompt pack、routing matrix、输出模板、Playdown 与 Habit 配置，防止当前源合同发生漂移。