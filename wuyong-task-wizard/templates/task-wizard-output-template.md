# Task Wizard Output Template

普通 Direct Execution 默认使用四段简体中文输出：

```text
结果
主要修改
验证结果
剩余风险（仅存在时）
```

没有剩余风险时省略最后一段。不得为了控制面完整性输出固定 YAML。

## 内部状态

Direct Execution 可在内存中保留轻量状态：

```yaml
goal:
scope:
allowed_root:
done_when:
verification:
high_risk_actions:
```

显式/复杂 Managed Workflow 才可记录 ledger 嵌套内容，例如 `workflow_control_gate_status=pending-admission`、`no-runtime-artifact` compatibility state、Slice、Habit/Delegation、Verification 和 persistence；这些字段不是默认顶层用户输出。

只有持久化 workflow、resume/takeover、bounded loop 或用户明确要求保存上下文时，才检查 `final_output_artifact_copies`、required context/artifact files。普通 Direct Execution 的最终回复不依赖 `final_response_allowed`。

任何 `used|satisfied|verified|completed` 或 real delegation 声明都必须附带真实 evidence。未运行验证命令时写 `unverified`；默认不 commit、不 push；force push 始终禁止。

`Verification Gate` 是唯一 completion authority；必须检查真实命令输出和 exit code。
