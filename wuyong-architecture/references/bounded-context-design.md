# Bounded Context Design

## 目标、输入与输出

输入领域候选、关键场景、术语冲突、组织/数据约束和当前系统边界；输出 Context 卡片、Context Map、职责、统一语言、owned data、上下游关系、集成模式和未决问题。

## 工作流

1. 找出语义冲突、业务不变量和不同变化节奏。
2. 结合 owner、数据一致性和部署约束提出拆分/合并候选。
3. 为每个 Context 定义职责、非职责、数据所有权和外部契约。
4. 用端到端业务场景验证边界；无法验证的内容标记 candidate。

## 与现有能力的关系

消费 Business Map 业务语义和 `domain-analysis` 候选；向 `module-design` 提供目标边界，但不把技术目录直接等同于 Context。
