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
  trusted persistence binding 和 bound CAS。
- 首次保存 exclusive create；更新使用最近 revision + 完整 Markdown digest；原子替换失败
  时保留旧文件。
- checkpoint 更新把既有 current snapshot 作为 historical CAS base：仍完整验证其 schema/
  envelope、revision 与完整 Markdown digest，但不要求该快照所绑定、已被后续合法推进替换的
  workflow-state hash 仍等于 live canonical state。新候选在写入前必须严格绑定当前 canonical
  state，原子替换后的 current snapshot 也必须再次通过同一 live state 引用校验；错误的当前
  state 或 CAS 条件都失败且不改写旧快照。
- route/admission/project/task/slice/workflow/run/state path/state digest 绑定不一致时零写；
  canonical Workflow state 只在顶层持有 workflow/run，checkpoint slice 绑定真实
  `admission_id`，可选 `snapshot_binding` work-unit 投影必须属于 canonical `work_units`。
- POSIX 使用 anchored descriptors、`O_NOFOLLOW`、directory `flock` 与 inode
  revalidation；Windows 使用 verified-parent handles、reparse rejection、named mutex 与
  handle-based atomic replace。
- `scripts/secure_control_file.py` 对 route/admission/snapshot input 做平台安全读取，并为已获授权的
  runtime root 提供有根目录约束、digest CAS、anchored temp 与 atomic replace 的小型控制文件写入；
  没有安全原语时 fail closed，不使用 check-then-open fallback。
- lease 或等价并发保护阻止同一 namespace 的并发 writer；registry 只存轻量索引和 links，
  不复制 canonical state。
- Markdown snapshot 只存 bounded summary、control block 与清理后的 artifact links；raw
  logs、trace、截图、录屏、JSON dump 和二进制进入 `ARTIFACT_ROOT`。
- Verification Gate 是唯一 completion authority；snapshot、worker result、cache 和
  checklist 都不能替代真实验证。

## Resume

`wuyong-task-resume` 只读解析当前工程的 canonical snapshot，验证 project/task binding、
CAS metadata、workflow state、workspace drift 与安全文件身份，然后回到 Wizard。省略 task
id 时按已校验 identity、expiry 与 workspace binding 的 active lease、coherent workflow/run
identity、branch/worktree 与 latest valid incomplete snapshot 的 deterministic dominance 自动选择。
同等可信且业务目标不同才返回 `needs_user_decision`。恢复自动 reconciliation Git/workspace
drift、刷新 preflight 内存 baseline，并生成标为 `not_run` 的受影响验证计划；普通命令不因
drift 被二次确认。

损坏的 inventory entry 被隔离到 diagnostics；存在唯一有效 dominant candidate 时不会因无关
损坏项阻断，显式选择损坏项仍失败。workflow/run identity 必须同时存在并同时匹配，半对 identity
不参与 dominance。`scripts/wizard_resume_preflight_bridge.py` 消费 canonical preflight，生成
可执行的受影响验证 action 与带 revision/digest 的 checkpoint update action，所有 action 初始
均为 `not_run`，不得冒充已经复验。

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
- `scripts/secure_control_file.py`：POSIX/Windows 控制文件安全读取与有根目录约束原子写入。
- `scripts/wizard_context_checkpoint.py`：从 canonical admission/state 派生 trusted persistence binding 并执行 bound CAS 的 checkpoint driver。
- `scripts/resume_load_plan.py`：minimal resume bootstrap。
- `scripts/wizard_resume_preflight_bridge.py`：生成 Wizard verification/checkpoint actions。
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
