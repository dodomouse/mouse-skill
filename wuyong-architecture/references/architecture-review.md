# Architecture Review

## 目标、输入与输出

输入 Architecture Map、Business Map、Code Map、ADR、质量场景和真实 diff；输出带 severity、evidence、affected refs、recommendation、status 与 residual risk 的 findings。

## 工作流

1. 固定 scope/revision/diff，检查所有事实源新鲜度。
2. 检查边界、数据所有权、公开契约、依赖规则和质量场景。
3. 区分 violation、accepted exception、proposal 与 unknown。
4. stale/unverified 证据只能形成 partial 或 gap，不能形成伪确定结论。

## 与现有能力的关系

它不是普通代码 Review，也不拥有完成状态；Verification Gate 可消费 findings，但仍独立判定任务结果。
