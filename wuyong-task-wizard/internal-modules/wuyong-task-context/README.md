# wuyong-task-context

内部 Managed Workflow 状态提供者：保存一份 project-local canonical snapshot，提供
revision/digest CAS、安全读取、lease/并发保护和跨会话恢复。普通 Direct Execution 不加载
本模块，也不创建任何 runtime root 或 task id。

## 何时启用

必须先由 Wizard 完成 Workflow Admission。仅当 admission 为
`contract-required|full-runtime`、`task_persistence_required=true` 且 Path/Policy 允许写入
时，才加载本模块。`control-only` 为成功零写；`blocked` 或 `route-not-ok` 为失败零写。

唯一当前快照：

```text
<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md
```

唯一关联 workflow state：

```text
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json
```

## 核心保证

- 新写 schema 为 `wuyong-project-task-context/v4`；legacy v3 只读，迁移仍需新的 admission、
  binding、receipt 和 bound CAS。
- 首次保存 exclusive create；更新使用最近 revision + 完整 Markdown digest；原子替换失败
  时保留旧文件。
- route/admission/project/task/slice/workflow/run/state path/state digest 绑定不一致时零写。
- POSIX 使用 anchored descriptors、`O_NOFOLLOW`、directory `flock` 与 inode
  revalidation；Windows 使用 verified-parent handles、reparse rejection、named mutex 与
  handle-based atomic replace。
- `scripts/secure_control_file.py` 对 route/admission/snapshot input 做平台安全读取；没有安全
  原语时 fail closed，不使用 check-then-open fallback。
- lease 或等价并发保护阻止同一 namespace 的并发 writer；registry 只存轻量索引和 links，
  不复制 canonical state。
- Markdown snapshot 只存 bounded summary、control block 与清理后的 artifact links；raw
  logs、trace、截图、录屏、JSON dump 和二进制进入 `ARTIFACT_ROOT`。
- Verification Gate 是唯一 completion authority；snapshot、worker result、cache 和
  checklist 都不能替代真实验证。

## Resume

`wuyong-task-resume` 只读解析当前工程的 canonical snapshot，验证 project/task binding、
CAS metadata、workflow state、workspace drift 与安全文件身份，然后回到 Wizard。省略 task
id 时只能采用 canonical reader 的唯一未完成任务规则，不能按时间猜测。

恢复加载由 `scripts/resume_load_plan.py` 固定为：

```yaml
resume_bootstrap: minimal
raw_evidence_loaded_by_link_only: true
load_additional_context_on_demand: true
full_history_default: false
all_skill_documents_default: false
```

旧 global task queue、六位 task index、standalone lease 命令和 correction lifecycle 已移除。
历史数据如需处理，必须使用隔离的显式迁移工具，不能进入当前 resume 或写入路径。

## 关键实现

- `scripts/project_context_snapshot.py`：canonical snapshot v4、CAS 与平台适配选择。
- `scripts/windows_snapshot_storage.py`：Windows verified-parent/reparse-safe 存储。
- `scripts/secure_control_file.py`：POSIX/Windows 控制文件安全读取。
- `scripts/wizard_context_checkpoint.py`：admission/binding/receipt 后的 checkpoint driver。
- `scripts/resume_load_plan.py`：minimal resume bootstrap。
- `scripts/tool.py`：只解析或初始化 project-local runtime roots；不分配 task id、不维护 queue/lease。

## 验证

Windows：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/windows/self-test.ps1
```

POSIX：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/self-test.sh
```
