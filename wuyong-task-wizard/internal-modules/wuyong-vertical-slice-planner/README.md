# wuyong-vertical-slice-planner

## 定位

把大型需求拆成从入口到验证闭环的 vertical slice，并形成 task graph、acceptance、evidence 和 rollback 边界。

普通任务不加载本 Module；它只在复杂任务确实需要形成 task graph 或有界批次时由 Wizard 按需加载。

## 适用场景

- 大任务需要拆成可验证薄切片。
- 需要明确执行顺序、依赖、风险和停止条件。
- 需要准备交给 `wuyong-task-playdown` 的串行任务链。

## 不适用场景

- 把横向大重构伪装成纵切片。
- 缺少目标或验收条件仍强行计划。
- 直接执行正式 Worker。

## 输入

- 目标、范围、约束和验收。
- code map、interface contract 和测试要求。
- 风险、依赖、证据和 rollback 要求。
- 每片期望的 `business_value`、`vertical_path`、`demo_or_verify` 和 `integration_owner`。

## 输出

- vertical slice 列表。
- task graph。
- 每片 `business_value`、`vertical_path`、`demo_or_verify`、`integration_owner`、acceptance、evidence 和 rollback。
- 每片 `dependency_status: ready | blocked`；未就绪依赖进入 `blocked_by`。

## 展开与收敛

使用 `expand → bounded batches → contract`：先展开覆盖端到端价值路径的候选切片，再按依赖和变更边界收敛为有界批次，最后仅为 `dependency_status=ready` 的批次形成 contract。`expand` 不授予额外写权限，`blocked` 批次必须保留 `blocked_by`，不能进入执行。

## 与其他 wuyong skill 的关系

- 接收 `wuyong-hmex-intake`、`wuyong-code-map` 和 `wuyong-interface-designer` 输出。
- 证据计划交给 `wuyong-evidence-guardian`。
- 正式长任务可升级到 `wuyong-task-playdown`。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-vertical-slice-planner/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-vertical-slice-planner\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-vertical-slice-planner/scripts/self-test.sh
```
