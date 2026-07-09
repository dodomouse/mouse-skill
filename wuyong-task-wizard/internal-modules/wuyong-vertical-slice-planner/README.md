# wuyong-vertical-slice-planner

## 定位

把大型需求拆成从入口到验证闭环的 vertical slice，并形成 task graph、acceptance、evidence 和 rollback 边界。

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

## 输出

- vertical slice 列表。
- task graph。
- 每片 acceptance、evidence、rollback 和 blocked 项。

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
