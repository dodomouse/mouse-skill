# ADR Management

## 目标、输入与输出

输入问题、约束、备选项、依据、影响范围和 Architecture refs；输出项目 ADR、索引、状态、后果及 supersedes/superseded_by 链。

## 工作流

1. 仅当决定涉及模块边界、数据所有权、公共 API、依赖规则、平台选择、重大质量属性或长期兼容策略时创建 ADR。
2. 记录 context、options、decision、consequences、evidence 和 Architecture refs。
3. 决定变化时新增 superseding ADR，不覆盖历史。
4. 校验 ADR ID 唯一、索引闭合和引用存在。

## 与现有能力的关系

ADR 保存长期架构理由；Managed Decision Graph 只记录 admitted Workflow 的执行因果，两者不得合并或互相替代。
