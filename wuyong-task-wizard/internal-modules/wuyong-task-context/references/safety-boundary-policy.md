# Safety Boundary Policy

使用字段：

- `sensitive_material_risk`
- `secret_risk`
- `raw_evidence_policy`
- `unauthorized_write_risk`
- `write_policy`
- `allowed_paths`
- `no_touch_paths`

若敏感资料、secret 或未授权写入风险为 `present`，且 project-local runtime roots 未被确认授权：

1. 优先阻断写入并要求当前 Managed admission 的 Path/Policy 授权。
2. 或只写 `redacted-stub`。
3. 或降级为当前对话内只读输出。

禁止把 raw evidence、secret、trace、截图、terminal transcript 或大型二进制证据写入 Markdown snapshot。

## Canonical Snapshot Storage Boundary

- POSIX 仅在 `dir_fd`、`O_NONBLOCK|O_NOFOLLOW`、directory `flock` 与 inode
  revalidation 全部可用时启用 canonical snapshot。
- Windows 仅使用 verified-parent handle 相对打开、reparse point 拒绝、拒绝
  `FILE_SHARE_DELETE` 的祖先句柄、named mutex 与 handle-based atomic rename。
- 两个平台都必须在读取前后复验 regular-file 类型、目录项/打开对象 identity 与
  size/mtime/ctime；junction、symlink、其他 reparse point、special file、路径交换或
  读中变化一律 fail closed。
- 缺少当前平台安全原语时不得退回 check-then-open、用户目录或外部 snapshot root。
