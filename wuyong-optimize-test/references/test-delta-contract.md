# Test Delta Contract

`test-change-contract.json` 用于把当前 slice 的行为改动映射到预期测试更新。

最小字段：

- `schema_version`
- `implementation_root`
- `test_root`
- `test_manifest`
- `changed_files`
- `behavior_change_detected`
- `changed_code_files`
- `needs_classification`
- `expected_test_updates`
- `verification_command`
- `gaps`

计划层状态只能是 `planned` 或 `planned_with_gaps`。它不写 `pass`，也不代表测试已经运行。

共变更检查层必须把每个 `changed_code_files` 条目映射到至少一个 `test/` 下测试文件；缺失映射进入 `missing_source_mappings` / `gaps`。

该 contract 只是计划，不是测试证据。只有真实测试命令输出或等价 Verification Gate 才能支撑 `pass` / `done`。
