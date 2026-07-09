---
name: wuyong-interface-designer
description: 当用户需要在实现前设计 API、CLI、文件格式、数据结构、UI 状态、事件或模块边界 contract，并明确兼容性和验收条件时使用。
---

# wuyong-interface-designer

`wuyong-interface-designer` 用于先定 contract，再做实现。

## 优先入口

- Work order 模板：`templates/work-order/template.md`
- Code map skill：`wuyong-code-map`

## 核心约束

- 不绕过已有接口、 schema、README 或约定。
- 新接口必须说明输入、输出、错误、版本、兼容性和测试方式。
- 必须列出 options，并标记 selected design。
- 重大接口决策必须输出 ADR 摘要或 ADR 草案。
- 不把设计稿当作已实现结果。
- 重大破坏性改动必须显式标记。

## 标准流程

1. 读取现有接口和调用点。
2. 定义目标用户、调用方、数据生命周期和错误边界。
3. 给出 interface contract 表、options 和示例。
4. 选择 selected design，并记录 ADR 摘要、向后兼容策略和迁移风险。
5. 给出最小验证方案。

## 交付与验证

交付包含 contract、样例、风险、验收标准、未决问题和测试建议。
