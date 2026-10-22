# Wizard Session Store

本目录是每次 `wuyong-task-wizard` 激活都会使用的未注册确定性 runtime package。它不分配
Managed Workflow `task_id`，不建立恢复状态机，也不改变 Verification Gate 的完成权限。

## 固定布局

```text
<WORKING_DIRECTORY>/
  codex_context/wizard-sessions/<session_id>/
    .wuyong-session.json
    current-context.md
    state.json
  codex_artifact/wizard-sessions/<session_id>/
    .wuyong-session.json
    manifest.json
    files/
```

`current-context.md` 保存最新的目标、决策、进度、验证和下一步摘要。
`state.json` 的 `progress` 按顺序保存每个节点的标识、时间和对应摘要；每个任务使用独立的 `session_id` 目录。
不得保存 secret、raw payload 或模型私有推理。可观察的命令输出、JSON、截图等中间产物写入
本次返回的 `files/`，checkpoint 对实际文件计算 SHA-256、大小和基础 secret scan 后更新 manifest。

## 生命周期

```bash
python3 wizard_session_store.py start \
  --working-directory <WORKING_DIRECTORY> \
  --context-summary <BOUNDED_SUMMARY>

python3 wizard_session_store.py checkpoint \
  --working-directory <WORKING_DIRECTORY> \
  --session-id <SESSION_ID> \
  --context-summary <BOUNDED_SUMMARY>

python3 wizard_session_store.py node-complete \
  --working-directory <WORKING_DIRECTORY> \
  --session-id <SESSION_ID> --node-id <STABLE_NODE_ID> \
  --context-summary <GOAL_PROGRESS_DECISIONS_VERIFICATION_NEXT_STEP>

python3 wizard_session_store.py finish \
  --working-directory <WORKING_DIRECTORY> \
  --session-id <SESSION_ID> \
  --status pass \
  --context-summary <FINAL_BOUNDED_SUMMARY>
```

`start` 在其他任务动作前执行。Host 在每个任务节点完成后自动调用 `node-complete`，保存后再进入下一节点；无需用户另行要求保存。
路由的 `checkpoint_trigger` 和 `checkpoint_command` 声明这一合同，由 Wizard Host 执行；CLI 不启动后台监听器。
节点标识使用 1–128 个 ASCII 字母、数字、点、下划线或连字符，并以字母或数字开头。
同一任务使用稳定且唯一的节点标识。
已保留节点若以相同摘要重试，则不重复追加。使用不同摘要重试时，返回错误。

新任务通过 `start` 分配新目录；helper 的节点由 Main 写入当前任务目录。节点保存不改变任务验收状态。
用户输入边界和未完成节点的重要进度调用 `checkpoint`。

Store 可用时在最终报告前用 `finish` 收口。通用归档不构成任务门禁：当前 session 的创建、checkpoint、
finish、store 根/锁安全或实际清理失败时，CLI 返回 `status: degraded`、`persistence_status: unavailable`、
`task_execution: continue`、`next_action: disable_session_store_for_current_task`、原始 `detail` 与
`operation/errno/winerror`，退出码 0。宿主必须读取结构化结果，停用本任务后续 Store 调用及 artifact 写入，
继续已授权工程任务；不反复初始化、不补调 finish，不向不安全存储写入或删除。库 API 仍抛出错误，
未保存状态不得报告成功。归档退出码不构成 Verification PASS，Managed canonical persistence 不适用此降级。

原子写入在目标同目录使用保留目标扩展名的临时文件，避免扩展名敏感 Windows 文件过滤层把 `.tmp`
和 `.json/.md` 分到不同虚拟卷而触发 WinError 17。仍使用 `os.replace`；失败不降级为覆盖复制，保留
原有完整性和路径检查。部分 checkpoint 或清理结果可能不完整，后续按历史校验处理，不伪造完成状态。

## 每个任务的容量

Context 默认上限为 10 MiB（10,485,760 字节），不预分配磁盘空间。
上限统计该任务 Context 目录内持久化文件的字节，包括 marker、最新摘要、状态及进度历史。
原子替换的临时文件不计入持久化容量；Artifact 的文件和容量独立管理。

`start --max-context-bytes <bytes>` 可设置 256 KiB 至 256 MiB，之后该任务沿用此上限。
单次安全摘要仍最多 64 KiB。容量不足时按顺序裁剪最早进度，始终保留最新一条和最新摘要。
结果返回 `context_total_size`、`max_context_bytes`、`progress_count` 和累计 `dropped_progress_count`。
已有的其他文件计入容量，但不自动删除。
最新记录仍无法容纳时，在改写 checkpoint 前返回错误并降级。

状态格式为 `wuyong-wizard-session-state/v2`。完整性有效的 v1 状态可只读加载，
下一次显式 checkpoint 才升级；缺失的旧历史计入 `dropped_progress_count`，不编造旧节点。
历史滚动裁剪不等于跨会话恢复。Managed canonical state 的合同保持独立。

## 最近三次保留合同

- 每次成功 `start` 后，只保留按不可变 `created_at`、再按 `session_id` 排序的最新 3 组已验证 pair。
- Context 与 Artifact 作为同一 session pair 清理；已验证归属的 prune intent 支持崩溃后的有界续删。
- 只识别并删除 `wizard-sessions/` 下拥有一致 `.wuyong-session.json` 的目录。
- 历史损坏、不完整、身份不匹配及无法验证的 pending prune 原样保留并返回 `history_warnings`；
  不自动移动、删除或伪造记录，不计入最新 3 组已验证 pair，也不阻断新任务及有效当前会话。
- 其他 `codex_context` / `codex_artifact` 内容、Managed Workflow canonical snapshot/state、未知目录、
  symlink、junction、reparse point 或损坏 marker 永不猜测删除；历史归属歧义按上述 warning 保留。
- 已有旧布局不会自动迁移或纳入三次保留；需要迁移时必须另行设计显式、可验证的迁移合同。

`history_warnings` 的每项包含 `session_id`、`phase`（`discovery|pending_prune`）、`detail` 与
`action: preserved`。warning 仅报告被保留的历史记录；当前 session 或真实清理失败由顶层 `degraded`
单独报告，不能伪报为已保存或已清理。

每个 artifact 文件上限 64 MiB、每个 session 合计上限 256 MiB；更大或受限材料必须使用已有的
专用 Artifact/平台能力，不能放宽本 store 的边界。

## 验证

```bash
python3 selftest.py.source
python3 ../../../../scripts/sync_wizard_routing_runtime.py.source --check
```
