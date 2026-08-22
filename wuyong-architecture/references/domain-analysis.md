# Domain Analysis

## 目标与输入

从用户目标、关键流程、Business Map、外部领域证据及 Code Map 实现线索识别业务能力；实现目录只能作为线索，不能反推业务事实。

## 输出

输出领域/子域候选、core/supporting/generic 分类、术语、能力、业务不变量、source refs、evidence status 与 gaps。

## 工作流

1. 固定范围、revision 和事实源新鲜度。
2. 区分业务事实、当前实现与设计提案。
3. 按业务能力和共同变化原因聚类，以关键场景反向校验。
4. 将新业务事实作为 Candidate Pack 回流 Business Map，不直接改写其 verified truth。
5. 为 `bounded-context-design` 提供候选，不提前决定源码模块。

## 与现有能力的关系

Business Map 是业务事实 owner；Business Knowledge 提供外部证据；Code Map 仅提供实现线索；Architecture Map 记录本轮接受状态与缺口。
