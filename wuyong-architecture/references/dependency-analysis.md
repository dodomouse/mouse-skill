# Dependency Analysis

## 目标、输入与输出

输入新鲜 Code Map、目标模块规则、契约和 ADR；输出 current/target 依赖边、allowed/forbidden/exception/unknown 分类、循环组件、影响范围、证据与迁移断点。

## 工作流

1. 固定源码 revision 并检查 Code Map freshness。
2. 把实现节点映射到 Architecture 模块稳定 ID。
3. 应用项目级允许/禁止规则，计算循环与跨边界影响。
4. 区分直接违规、组合根协调、已接受例外与证据缺口。
5. 每项 finding 关联具体依赖边和 Code Map evidence ref。

## 与现有能力的关系

Code Map 拥有扫描、静态节点、边和确定性查询；本 operation 只拥有目标规则与架构解释，不复制扫描器。
