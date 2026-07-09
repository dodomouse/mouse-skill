# Integration With Task Wizard

## Activation

- `$wuyong-task-wizard`：保持 6 项主菜单，task context 状态为 `pending-allocation`。
- `$wuyong-task-wizard 123456`：优先 resume protocol，不显示普通主菜单。

## Allocation

当任务目标、路径与资料边界、安全边界、root 策略、权限、验收和停止条件足够明确后，wizard 调用：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/tool.py create --contract task-contract.json
```

## Output

所有 Task Wizard Output 增加 `Task Context Status`，字段包括：

- task_context_status
- global_task_no
- task_id
- current_run_id
- task_context_root
- task_record
- resume_command
- lease_status
- safety_boundary_status
- task_kb
- context_links
- resume_loaded_files
- blocked_reason

## Closeout

closeout footer 必须打印任务编号和恢复命令。closeout 后继续执行下一步前，仍然必须执行 Habit Re-Entry Gate，并重新校验 Active Route Skills。
