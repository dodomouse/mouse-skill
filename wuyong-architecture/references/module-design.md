# Module Design

## 目标、输入与输出

输入 Context Map、Code Map、部署/语言/SDK/CLI/Agent 约束；输出 current/target 模块、职责、owner、公开契约、数据所有权、允许/禁止依赖和代码放置准则。

## 工作流

1. 先按业务职责确定模块，再在模块内部采用必要技术分层。
2. 定义最小公开契约，隔离 application composition、adapter 与 platform 能力。
3. 检查共同变化原因、耦合和部署约束。
4. 公共模块仅在语义一致、契约稳定、owner 明确、生命周期解耦且依赖变清楚时提取。
5. 跨 Context 业务概念优先显式契约、受控重复或 Shared Kernel，不自动进入 `common`。

## 与现有能力的关系

Code Map 描述现状；本 operation 描述目标模块。结果供 `dependency-analysis`、ADR 和重构规划消费。
