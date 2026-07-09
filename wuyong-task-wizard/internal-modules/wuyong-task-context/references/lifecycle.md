# Lifecycle

## States

- `pending-allocation`: wizard 尚未收集足够任务目标、路径、安全边界和验收条件。
- `created`: 已分配全局任务编号并创建首个 run。
- `loaded`: 已按任务编号加载上下文。
- `resumed`: 新 run 已创建，等待 Habit Re-Entry Gate。
- `blocked`: 安全边界、lease 或路径规则阻塞继续。
- `redacted-stub`: 只能写脱敏占位记录。

## Flow

1. `init-root` 初始化 registry。
2. `create` 写 task-record、task-card、resume-card、latest-run、run-record、lease。
3. `checkpoint` 更新 run checkpoint 和 task-record 的 last checkpoint。
4. `closeout` 写 closeout footer 并标记 run closeout 已打印。
5. `release-lease` 在当前 run 完成或暂停后释放 lease。
6. `resume` 加载上下文并输出恢复摘要；真正恢复执行前必须通过 Habit Re-Entry Gate。
