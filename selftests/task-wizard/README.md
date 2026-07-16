# Task Wizard Selftest

入口：

```bash
python3 scripts/run_task_wizard_selftest.py
```

该 deterministic selftest 不调用 LLM、不访问真实项目，也不创建 `CONTEXT_ROOT` 或 `ARTIFACT_ROOT`。它检查当前合同：

- 唯一公开入口与 no-menu Instruction Analysis；
- native Codex 默认方法 provider；
- bugfix、只读分析、小功能等默认走 Direct Execution；
- 工程动词授权当前仓库内的相关修改和测试，不重复确认；
- Superpowers 仅显式选择，缺失时默认 native fallback；
- 普通任务不强制 Workflow Admission、task number 或 runtime artifact；
- Managed Workflow 仅用于显式 workflow/loop、长任务、恢复或真实协调需求；
- 高风险仓库外写入、生产、凭据、不可逆迁移和未授权发布动作仍会询问或阻断；
- Verification Gate 只接受真实命令输出与 exit code；
- 普通最终输出为结果、主要修改、验证结果和必要的剩余风险；
- lite/full/ultra 并发数保持自适应 preference，而不是伪造硬 floor。

测试会读取 Task Wizard SKILL、prompt pack、routing matrix、输出模板、Playdown 与 Habit 配置，防止当前源合同发生漂移。
