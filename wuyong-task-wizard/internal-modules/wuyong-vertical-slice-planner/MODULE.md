---
name: wuyong-vertical-slice-planner
description: 当用户需要把大型需求拆成从入口到验证闭环的薄切片，明确每片目标、范围、依赖、测试、证据和回滚边界时使用。
---

# wuyong-vertical-slice-planner

`wuyong-vertical-slice-planner` 是 native Codex 的精简规划规则，把确实复杂的任务拆成可独立验证的最小纵切。普通任务不加载本 Module；普通小任务可直接使用轻量 slice，不强制生成正式计划文档或等待用户审批。

## 优先入口

- Work order 模板：`templates/work-order/template.md`
- Autotest MVP playbook：`playbooks/autotest-mvp.md`
- 正式长任务可升级到：`wuyong-task-playdown`

## 核心约束

- 每个 vertical slice 必须能进入 task graph。
- 每个 slice 必须声明 `business_value`，给出用户可见价值或明确验证价值。
- 每个 slice 必须声明从入口到持久化、集成或验证闭环的 `vertical_path`，不得只列横向技术层。
- 每个 slice 必须声明 `demo_or_verify` 和 `integration_owner`。
- 每个 slice 必须声明 `dependency_status: ready | blocked`；依赖未就绪时写入 `blocked_by`，不得进入 contract 或执行。
- 每个 slice 必须包含实现范围、测试范围、acceptance、evidence、rollback 和停止条件。
- 不把横向“大重构”伪装成纵切片。
- 依赖不清时先产出 blocked 或 decision request。

## 标准流程

1. 确认目标、边界和验收。
2. 按 `expand → bounded batches → contract` 展开候选路径、收敛有界批次，再形成可执行 contract。`expand` 只扩展规划视野，不授权写入或 Material Scope Expansion。
3. 按入口、核心路径、集成点、验证和风险拆片。
4. 为每片定义 `business_value`、`vertical_path`、输入、输出、变更路径、测试命令、`demo_or_verify`、acceptance 和 evidence 路径。
5. 标记 task graph 依赖、`dependency_status`、`blocked_by`、`integration_owner`、并行性、rollback 点和剩余风险。
6. 只有 `dependency_status=ready` 的有界批次才可生成 contract；需要正式串行执行时交给 `wuyong-task-playdown`。

## 交付与验证

交付包含 slice 列表、执行顺序、每片 `business_value`、`vertical_path`、`demo_or_verify`、`integration_owner`、`dependency_status`、`blocked_by`、验收、证据计划和 blocked 项。
