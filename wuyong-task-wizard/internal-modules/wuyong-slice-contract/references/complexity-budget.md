# Complexity Budget

Default slice budget:

- `primary_goal` count: 1. primary_goal 最多 1 个。
- `primary_output` count: 1. primary_output 最多 1 个。
- `expected_files`: 当前 Acceptance 预计修改的具体文件。
- `expected_module_count`: 当前 Acceptance 预计覆盖的业务模块数量。
- `material_expansion_signals`: 新业务模块、公共合同、依赖、Schema/Migration、构建、CI、发布配置或架构改造信号。
- Dependency changes: not allowed by default.
- Database changes: not allowed by default.
- Global config changes: not allowed by default.
- Lockfile changes: not allowed by default.
- Cross-module changes: not allowed by default.
- 默认不允许改依赖、数据库、全局配置、锁文件或发布配置，除非用户明确授权。
- 默认不允许跨多个业务模块。
- Combined analysis + design + implementation + tests + docs + knowledge write: not allowed by default.

Stop and split when:

- The task needs more than one business objective.
- Changed File 明显超出 `expected_files` 且无法逐一映射到 Acceptance；文件数量本身只作为风险信号。
- The task needs a dependency, database, global config, lockfile, release or publishing change not explicitly authorized.
- The task spans multiple business modules.
- The agent needs to decide product behavior, user-facing copy semantics, pricing, legal, policy, permission or data-retention tradeoffs.

Allowed continuation:

- Read-only slices may auto-continue when `status=done`.
- Write slices require explicit `allowed_files`, `no_touch`, change budget, Changed File scope mapping and verification before execution.
- Only `status=done` can advance the pipeline.
