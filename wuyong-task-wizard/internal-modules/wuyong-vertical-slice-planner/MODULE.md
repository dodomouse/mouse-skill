---
name: wuyong-vertical-slice-planner
description: 当用户需要把大型需求拆成从入口到验证闭环的薄切片，明确每片目标、范围、依赖、测试、证据和回滚边界时使用。
---

# wuyong-vertical-slice-planner

`wuyong-vertical-slice-planner` 是 native Codex 的精简规划规则，把确实复杂的任务拆成可独立验证的最小纵切。普通小任务可直接使用轻量 slice，不强制生成正式计划文档或等待用户审批。

## 优先入口

- Work order 模板：`templates/work-order/template.md`
- Autotest MVP playbook：`playbooks/autotest-mvp.md`
- 正式长任务可升级到：`wuyong-task-playdown`

## 核心约束

- 每个 vertical slice 必须能进入 task graph。
- 每个 slice 必须有用户可见价值或明确验证价值。
- 每个 slice 必须包含实现范围、测试范围、acceptance、evidence、rollback 和停止条件。
- 不把横向“大重构”伪装成纵切片。
- 依赖不清时先产出 blocked 或 decision request。

## 标准流程

1. 确认目标、边界和验收。
2. 按入口、核心路径、验证和风险拆片。
3. 为每片定义输入、输出、变更路径、测试命令、acceptance 和 evidence 路径。
4. 标记 task graph 依赖、并行性、rollback 点和剩余风险。
5. 需要正式串行执行时交给 `wuyong-task-playdown`。

## 交付与验证

交付包含 slice 列表、执行顺序、每片验收、证据计划和 blocked 项。
