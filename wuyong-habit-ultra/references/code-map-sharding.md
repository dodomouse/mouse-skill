# Code-map / Source-map Sharding

## Cheap Inventory

cheap inventory 是 Phase 0，只读、低成本、可中断。推荐步骤：

1. 确认 `implementation_root`、allowed reads、no_touch、artifact/context roots。
2. 使用 `rg --files` 或等价只读枚举生成文件清单。
3. 统计顶层目录、扩展名、manifest、CI、测试、文档、入口候选。
4. 标记 generated/vendor/binary/raw evidence 排除项。
5. 输出 inventory summary 和 evidence links。

必须排除：

- `.git/**`
- `node_modules/**`
- `vendor/**`
- `dist/**`
- `build/**`
- `coverage/**`
- `.next/**`
- `.turbo/**`
- generated artifacts
- binary files
- raw logs

## Semantic Shard Plan

分片不允许只按字母分。必须优先按语义路径、模块、入口、接口、数据、测试、构建、运行时、风险边界分。

每个 shard 必须包含：

- `shard_id`
- `role`
- `scope_globs`
- `exclusion_globs`
- `expected_findings`
- `evidence_budget`
- `cross_shard_dependencies`

每个 shard agent 只能对自己的 `scope_globs` 下结论；跨范围内容标记为 `needs_cross_shard_review`。

## Agent 数量计算

Ultra baseline target preference 为 8，不设置 mode 静态硬上限。code-map desired target 建议：

```text
desired =
  reserved_control_agents
  + semantic_shard_count
  + additional_specialist_count
```

effective target 再由以下因素裁剪为有限整数：

- 当前真实 ready work units 数量。
- runtime spawn capacity。
- rate-limit、CPU、memory capacity。
- 文件 / 目录写冲突。
- candidate / worktree 隔离状态。
- verification resource capacity。
- task-specific user ceiling。
- risk level 和安全串行规则。

如果 semantic shards 少于 baseline，应按 materialized ready work 和当前 wave 合法 downshift，并记录 downshift reason。runtime capacity 低于 baseline 不应仅因此 blocked；只有缺少可运行 work unit、授权、cleanup、真实 delegation evidence 或 verification/resource gate 不满足时才 blocked / planning_required。当前 wave 仍必须按 `spawn_batch_size` 尽量并发启动真实 shard / specialist agents；pending batch 必须记录 `real_spawn_batch_start_status`、pending work unit ids 和 downshift reason。

## Code Map 产物

最终 code map 输出必须包含：

- `repo_overview`
- `roots_and_boundaries`
- `entrypoints`
- `module_map`
- `interface_map`
- `data_flow_map`
- `dependency_graph_summary`
- `tests_and_verification_map`
- `build_ci_runtime_map`
- `ownership_or_unverified_owner`
- `change_hotspots`
- `risk_and_no_touch_paths`
- `evidence_manifest`
- `unknowns_and_unverified_claims`
- `next_minimum_verification_path`

未验证 owner、contract、dependency、data flow 或 runtime behavior 必须标记为 unverified。
