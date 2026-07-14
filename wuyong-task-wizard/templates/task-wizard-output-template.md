# Task Wizard Output

默认输出只使用以下七个顶层字段：

```yaml
instruction_summary:
route:
workflow_control_decision:
current_slice:
delegation_summary:
verification_decision:
result_or_next_decision:
```

`workflow_control_gate_status=pending-admission` 时只阻断执行，不阻断 Instruction Analysis 或 route classification。只有 admission 的 `workflow_control_decision.status` 返回 `control-only`、`contract-required` 或 `full-runtime` 且相应边界满足后，route 才可进入执行。

`route` 内按需嵌套 `route_template`、`requested_modifiers`、`normalized_call` 与 `normalization_target`；不得为 modifier 新增顶层字段。`control-only` 必须记录 `no-runtime-artifact`，`contract-required|full-runtime` 才能在边界满足后写 runtime artifact。

详细 ledger 只在 resume、loop、publish、high risk、路径/资源冲突或用户明确要求时展开，并作为以上七个字段的嵌套内容；不得增加默认顶层字段。可按需嵌套 Slice Progress Ledger、Policy Decision、Test Co-change Gate、Habit/Delegation、Runtime/Foundation、Evidence、Change Impact Review、Verification Gate、Closeout Sync 或 Publish Package Gate。

兼容语义映射：Current Understanding → `instruction_summary`；Slice Contract / Playdown Pipeline / Execution Gate → `current_slice` 与 workflow ledger；Result Status / Next Action → `result_or_next_decision`。这些名称不是额外顶层字段。

Healthcheck route 可在 `result_or_next_decision` 下嵌套 Healthcheck Result Matrix：

```yaml
  healthcheck:
    selected_healthcheck_mode:
    installed_skill_count:
    partial_or_unverified_items:
    final_healthcheck_decision:
```

Verification Gate 的条件 ledger：

```yaml
  verification_gate:
    acceptance_matrix:
    completion_decision:
    cannot_claim_done_reasons:
```

缺实际 evidence 时不得声称 completed 或已完成。

Final Output Persistence Gate 作为 closeout 嵌套 ledger；字段 `final_response_allowed: true / false` 表示是否允许发送最终回复：

```yaml
  final_output_persistence:
    final_output_artifact_copies:
    required_context_files:
    required_artifact_files:
    final_response_allowed: false
```

任何 `used`、`satisfied`、`verified`、`completed` 或 real delegation 声明都必须附带实际 evidence。默认不 commit、不 push；force push 始终禁止。
