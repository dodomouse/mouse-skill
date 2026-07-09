# Resume Protocol

当用户输入：

```text
使用 $wuyong-task-wizard 123456
$wuyong-task-wizard 123456
```

wizard 必须先进入恢复协议，不显示普通 6 项主菜单。

## Required Output

```text
# Task Resume

## 1. 恢复摘要
## 2. 已加载上下文
## 3. 安全与并发检查
## 4. 请选择恢复方式
```

恢复摘要必须包含任务编号、task_id、项目、原任务目标、最近状态、最近 run、最近完成、最近 blocker、最近 closeout 和下一步建议。

已加载上下文必须以 `resume_load_plan` 区分 minimal bootstrap 和延迟加载项。默认 bootstrap 只读取 task-record、resume-card、latest-run、lease 和 context-links，并直接返回 roots 与 effective_config：

- TASK_CONTEXT_ROOT
- IMPLEMENTATION_ROOT
- CONTEXT_ROOT
- ARTIFACT_ROOT
- KNOWLEDGE_ROOT
- allowed paths
- no-touch paths

默认不得加载 raw evidence、全量 task-kb 或历史 run。handoff、run summary、closeout、evidence manifest、artifact links、task-kb/facts.md、task-kb/code-map.md 和 task-kb/open-questions.md 只能在用户或当前步骤需要时按需读取。

恢复执行前必须：

1. 检查 lease。
2. 重新读取 Correction Memory Status。
3. 输出 Active Route Skills。
4. 通过 Habit Re-Entry Gate。
