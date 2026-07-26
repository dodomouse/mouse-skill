# wuyong-habit

`wuyong-habit` 是 Wizard 内部的真实委派兼容层。`lite`、`full`、`ultra` 只保留为旧输入归一化信号，不再对应固定 Agent 数、角色覆盖或满载协议。

当前合同只保留：

- 独立 Work Unit 的 `owned_paths` 与 `dependencies`；
- 唯一 `assignment_id` 和真实 `runtime_agent_id|spawn_call_id`；
- 路径与共享状态冲突检查；
- Worker `result_reference`；
- 无真实 Subagent 时默认 `single_agent_fallback`；
- 仅 `real_parallel_required=true` 时因缺少真实并行能力阻断；单个 assignment 不构成真实并行。

实现工具由 `wuyong-runtime-foundation` 和 `wuyong-workflow-runtime` 按需提供。

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-habit/scripts/self-test.sh
```
