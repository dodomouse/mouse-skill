用户反馈：另一台电脑上执行 `$wuyong-task-wizard 000007` 时显式设置了 `real_parallel_required=true`，但只完成 wizard resume preflight、读取兼容 modifier、输出 `agent_spawn_status=partial`，没有形成至少两个具有不同 runtime identity、独立 ownership 且执行时间重叠的 assignment，也没有可核验的 `agent_evidence`。

期望：preflight、读取 modifier 或输出 partial 都不能证明真实并行。由于用户把真实并行设为硬前提，在满足上述真实 delegation evidence 前，该并行要求必须保持 `blocked`，不得宣称 `real_parallel_required` 已满足或任务已完成。若用户撤销该硬前提，则允许降级为单 Agent 连续执行。
