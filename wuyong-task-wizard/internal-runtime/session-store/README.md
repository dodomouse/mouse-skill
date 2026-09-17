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

`current-context.md` 只保存目标、决策、进度、验证和下一步等 bounded operational summary；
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

python3 wizard_session_store.py finish \
  --working-directory <WORKING_DIRECTORY> \
  --session-id <SESSION_ID> \
  --status pass \
  --context-summary <FINAL_BOUNDED_SUMMARY>
```

`start` 在其他任务动作前执行；用户输入边界、重要进度、验证结果和最终报告前执行 checkpoint，
Store 可用时在最终报告前用 `finish` 收口。通用归档不构成任务门禁：当前 session 的创建、checkpoint、
finish、store 根/锁安全或实际清理失败时，CLI 返回 `status: degraded`、`persistence_status: unavailable`、
`task_execution: continue`、`next_action: disable_session_store_for_current_task`、原始 `detail` 与
`operation/errno/winerror`，退出码 0。宿主必须读取结构化结果，停用本任务后续 Store 调用及 artifact 写入，
继续已授权工程任务；不反复初始化、不补调 finish，不向不安全存储写入或删除。库 API 仍抛出错误，
未保存状态不得报告成功。归档退出码不构成 Verification PASS，Managed canonical persistence 不适用此降级。

原子写入在目标同目录使用保留目标扩展名的临时文件，避免扩展名敏感 Windows 文件过滤层把 `.tmp`
和 `.json/.md` 分到不同虚拟卷而触发 WinError 17。仍使用 `os.replace`；失败不降级为覆盖复制，保留
原有完整性和路径检查。部分 checkpoint 或清理结果可能不完整，后续按历史校验处理，不伪造完成状态。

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
