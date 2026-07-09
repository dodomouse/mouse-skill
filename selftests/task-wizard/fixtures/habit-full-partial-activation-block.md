用户反馈：另一台电脑上执行 `$wuyong-task-wizard 000007` 和 `$wuyong-habit-full` 时，只完成了 wizard resume preflight、读取 habit-full / correction-memory、输出 `habit_mode=wuyong-habit-full` 和 `agent_spawn_status=partial`，但没有真实启动 full floor 的 4 个独立 agents，也没有完整 Habit Mode Status / Progress Status / agent_evidence。随后又直接进入测试命令发现，退化为单会话执行。

期望：把该情况作为 hard gate。preflight、读取 skill、输出 habit_mode 或 partial 都不等于 full active；在没有满足 full floor 的 4 个真实独立 agents 和可核验 agent_evidence 前，必须阻止测试发现、pytest/typecheck/build、源码实现搜索、写文件和 PASS/completed 声明。
