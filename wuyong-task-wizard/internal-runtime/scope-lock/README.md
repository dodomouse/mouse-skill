# Scope Lock Runtime

本目录是 `wuyong-task-wizard` 的确定性范围守卫，不是 Skill、公开入口或新的认知方法。

Scope Lock 遵循一个边界：

```text
读取可以扩大到理解问题所需的范围；
写入只能覆盖用户明确要求的结果，以及没有它就无法完成该结果的最小必要支持修改。
```

Direct Execution 在第一次写入前只需在内存中形成轻量 Scope Lock，不创建任务号、
`codex_context`、`codex_artifact`、Slice Contract 或 Worktree。Managed Workflow
仍可使用完整 Slice Contract，并在收口时把 Changed File 交给同一个 Scope Guard。

## 输入与输出

`scope_guard.py` 接收 JSON Scope Lock，核心输入为：

- `primary_goal`
- `acceptance`
- `expected_write_paths`
- `no_touch`
- `preexisting_dirty_files`
- `changed_files`
- `change_scope_map`

`change_scope_map` 的 `reason` 只允许：

```text
requested_change
required_support
test_for_requested_behavior
```

输出状态为：

```text
in_scope | scope_expansion_required | out_of_scope | blocked
```

优先级为 `blocked`、`scope_expansion_required`、`out_of_scope`、`in_scope`。
命中 `no_touch` 或未授权的任务前 Dirty File 时阻断；缺少 Acceptance 映射或 reason
非法时判为 `out_of_scope`；未授权的物质范围扩展判为
`scope_expansion_required`。

`expected_write_paths` 是当前任务预计修改的具体文件集合，不是目录级通行证。
`allowed_paths` 只回答“能否访问”，Scope Lock 回答“是否应该修改”，二者必须同时满足。

## 命令

```bash
python3 wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py \
  --input-file scope-lock.json
```

```bash
python3 wuyong-task-wizard/internal-runtime/scope-lock/selftest.py
```
