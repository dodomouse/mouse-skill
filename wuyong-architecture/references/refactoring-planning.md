# Refactoring Planning

## 目标、输入与输出

输入 current Code Map、target Architecture Map、ADR、测试和运行约束；输出有序阶段、依赖顺序、兼容桥、验证点、回退条件、切换与清理条件。

## 工作流

1. 识别 seam、风险热点和必须先稳定的契约。
2. 优先切断高风险依赖，建立兼容层或双写/适配策略。
3. 分批迁移行为与数据，逐步切换消费者。
4. 每阶段定义可观察验收、回退条件和过渡层删除条件。
5. 计划保留 current/target/delta refs，不把未来状态写成当前事实。

## 与现有能力的关系

本 operation 只产出迁移设计；assignment、lease、恢复与持久化由 Wizard 判断后准入 Workflow Runtime，最终由 Verification Gate 验收。
