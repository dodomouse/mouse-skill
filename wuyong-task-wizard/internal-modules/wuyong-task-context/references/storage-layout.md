# Storage Layout

## Canonical Managed Snapshot

Managed Workflow 只有在 admission 为 `contract-required|full-runtime`、
`task_persistence_required=true` 且 Path/Policy 允许后，才创建：

```text
<IMPLEMENTATION_ROOT>/
  codex_context/
    <project_slug>/
      tasks/
        <task_id>/
          snapshot/
            current-context.md
```

每个 task 只有一份 current snapshot，不保留 backup/history，也不把临时文件当恢复候选。
路径只由 canonical `IMPLEMENTATION_ROOT`、`project_slug` 与 `task_id` 决定；不得回退到
`$HOME`、`CODEX_HOME`、环境覆盖或其他项目。Direct Execution 与 `control-only` 零写，
blocked admission 或 `route-not-ok` 失败且零写。

首次保存 exclusive create；后续保存使用最近 revision + 完整 Markdown digest CAS。
候选在同目录 flush/fsync、完整回读校验后原子替换。新写 schema 是
`wuyong-project-task-context/v4`；v3 只读，迁移也必须重新取得 admission、trusted persistence binding
并执行 bound CAS。

更新中的既有 `current-context.md` 是 historical CAS base：仍完整验证 snapshot
schema/envelope、revision 与完整 Markdown digest，但不要求其引用的、已由 Workflow 合法推进
替换的 state hash 继续匹配 live canonical bytes。新候选必须绑定 checkpoint driver 验证的当前
canonical state；原子替换后的唯一 current snapshot 再按当前 state 做严格引用校验。错误 state
或 revision/digest CAS 均在 replace 前失败，目录与旧快照保持不变。

目录存在或 payload 合法不代表已授权。只有 checkpoint driver 安全重读 canonical state、
校验 route/admission/workflow binding 后生成的进程内
`TrustedPersistenceBinding`，才能调用 save。binding 不能由 CLI/JSON 注入或持久化。

## Canonical Workflow State

```text
<IMPLEMENTATION_ROOT>/
  codex_artifact/
    aiskill-runtime/
      runs/
        <run_id>/
          workflows/
            <workflow_id>/
              workflow-state.json
```

项目相对路径固定为
`codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`。
每次 resume/list/validate 都重新打开并复验：不超过 16 MiB、regular file、无 symlink 或
reparse point、读取前后 identity/size/mtime/ctime 不变，并对本次 bytes 重算 SHA-256。
canonical state 顶层 `workflow_id`、`run_id` 与 snapshot/binding 必须一致；checkpoint
`slice_id` 与 state 的真实 `admission_id` 绑定，存在 `snapshot_binding.slice_id`、
`work_unit_id` 或 `work_unit_ids` 时还必须映射到 canonical `work_units`。只有 legacy state
继续校验历史顶层 `slice_id`。

## 平台安全边界

- POSIX：anchored `dir_fd`、`O_NONBLOCK|O_NOFOLLOW`、directory `flock` 与 inode
  revalidation。
- Windows：verified-parent handles、reparse rejection、拒绝 `FILE_SHARE_DELETE` 的祖先
  句柄、named mutex 与 handle-based atomic replace。
- 控制文件由 `scripts/secure_control_file.py` 读取；路径交换、special file、symlink、
  junction、reparse point 或读中变化均 fail closed。

这些 digest 是完整性关联，不是数字签名、HMAC、nonce 或 freshness 证明。

## Context 与 Artifact 分流

`current-context.md` 只保存 bounded summary、machine-readable control block 与清理后的
artifact links。raw logs、terminal transcript、trace、截图、录屏、完整 JSON dump 和
二进制进入项目级 `codex_artifact`，由 Artifact Provenance 管理 manifest 与 integrity。

registry 只能存轻量索引和 canonical links；不得复制 workflow state 或形成另一个恢复
source of truth。lease 或等价并发保护必须覆盖同一 task/workflow namespace 的 writer。

## Removed Legacy Lifecycle

旧 global task root、六位 task index、standalone lease/queue 命令与 correction lifecycle 已
从当前 Module 删除。历史迁移不得成为新的 canonical state，也不得进入默认 bootstrap。

`resolve-runtime-roots` 与 `init-project-runtime-roots` 仍可作为显式确定性 helper：前者解析
project-local roots，后者只在授权后非破坏性创建最小 layout。两者都不分配 task id、不写
raw evidence、不创建 verified knowledge，也不覆盖已有 README/AGENTS。
