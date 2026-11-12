# Scope Drift Runtime

## P0 Scope containment contract

Current semantics v4 persists one immutable `task_scope_kernel`: primary goal,
primary output, user acceptance, non-goals, user constraints, explicit
`no_touch`, and their canonical SHA-256. Legacy `acceptance`, `out_of_scope`,
`constraints`, and `no_touch` names are accepted only by `create-session` and
are immediately normalized. `update-session` cannot change any kernel field.

`derived_acceptance` is a separate append-only extension. Every addition must
name its immutable user-acceptance source or a current, digest-verified live
evidence source. It cannot replace, delete, shadow, or rewrite user acceptance.

`required_support` is admitted only by structured evidence. A free-form
rationale is optional and never sufficient. Live code/schema/generated
references must resolve inside the repository and their source contents must
actually reference the target. Code references bind an exact source span using
`path#Lx`, `path:x`, `path#Lx-Ly`, or `{path,start_line,end_line}` and a target
file with an optional symbol. Python `calls`/`imports`/inheritance and bounded
name access use AST nodes contained by that span; other languages require a
relation-specific call/import/include/inheritance/access form inside only the
specified bounded text, after comment removal. The runtime never searches the rest of the file as a
fallback. Compiler, test, and runtime evidence is bound to
a canonical catalog entry whose digest is recomputed and whose command, source,
oracle, return code, status, and target are checked. Graph evidence lazy-loads
the canonical Graph IR validator only when a `graph_edge` item is present;
stale graph facts remain candidates and require an independent live source.

Side-quest findings are reclassified as `unrelated_change` and blocked. Scope
pressure and contraction-review findings remain deterministic advisories and
never request confirmation.
For semantics v4, completion uses a fixed two-stage protocol. Verification first
issues an opaque, same-process pre-close receipt bound to the complete Gate result,
Session, contract, task kernel, and final diff. Scope then rechecks that diff under
the repository close lock and atomically persists `closed` plus a
`verified_completion_record`. Only a reloaded or locally prevalidated persisted
record turns the acceptance result into final PASS and returns
`completion_stop.stop_modifying=true`; incomplete evidence stays `unverified`
and active with `verify/stop_modifying=true`. Failed verification returns
`fix_from_verification_evidence/stop_modifying=false`; blocked or timed-out
verification stops without closing. An already closed Session rejects further
scope updates and audits.
管理性关闭不生成已验证完成记录，因此不能表示任务已经完成。
`close_scope_session_result` 分开返回已关闭的规范 Session、
`task_completion_claimed=false` 和结构化的派生索引清理警告。兼容入口
`close_scope_session` 仍返回规范 Session 映射，并发出清理警告。损坏的同仓库
Session 可以导致索引清理未完成，但不会再把已经持久化的关闭结果转换成异常，
也不会改写该损坏 Session；调用方必须单独诊断警告。关闭后唯一允许的更新是
追加 `follow_up_findings`，它保留 `closed`/停止语义，不能改变范围、验收条件或
工作区分类。

本目录提供确定性的工作区基线和最终范围漂移审计。Git worktree 使用 Git-native
HEAD、branch、status 与 diff 证据；普通已存在目录使用确定性递归文件系统基线与 diff，
不要求目录已初始化为 Git 仓库。它不是写入审批器，也不会因为 Dirty File、预期文件
数量、支持文件或普通本地工程动作要求用户确认。

## 执行链

```text
create-session
  → Git worktree 记录 HEAD/branch/status/diff；普通目录递归记录文件/目录 state、mode 与内容指纹
native execution
  → GPT-5.6 直接修改完成目标所需的工作区内文件
update-session (optional)
  → 根据新代码事实更新 expectation/acceptance
audit-diff
  → 以当前工作区的 Git 或文件系统 diff 生成最终 Changed File 与 change_scope_map
```

`expected_write_paths` 和 `expected_write_roots` 只是初始 expectation/hint，不是 ACL。
新增必需源码、测试、配置、schema、协议、构建文件或生成产物直接进入最终分类，
没有预写路径批准或扩围确认。

## Dirty workspace

Session 创建时的整个工作区是 authoritative baseline。Git 模式记录：

```yaml
preexisting_dirty_files: []
baseline_file_states: {}
task_changed_files: []
```

任务可以连续修改任务前已经 Dirty 的文件。Dirty 状态、fingerprint 变化或旧 Patch 不是最终
Patch 的严格子集都不会阻断，也不存在 Dirty File 人工批准。基线和当前状态只用于区分任务前
修改、本任务修改、最终报告和 drift 诊断；Runtime 不执行 reset/restore。
普通目录没有 Git Dirty 分类；它把创建 Session 时的递归快照直接作为任务前基线。

## Final classification

最终 `actual_changed_files` 只来自 Runtime 重新观测的工作区：Git 模式使用 Git-native diff，
文件系统模式使用基线与当前递归快照的指纹差异。Caller claim 是可选 diagnostic，漏报或虚报
不会覆盖真实 diff，也不会单独阻断。`change_scope_map` 在执行后生成，reason 为：

```text
requested_change
required_support
test_or_verification_support
generated_or_tool_output
unrelated_change
```

前四类正常允许；其中 `required_support` 必须来自执行后的显式 `change_scope_map` 且包含经过
Runtime 验证的结构化 evidence；`rationale` 可选且不能替代 evidence。只有 exact expected path 可确定映射为 `requested_change`；expected root 的后代不会
自动获得该分类。测试与生成物可按路径确定分类；
其他未解释的源码或配置变更默认 `unrelated_change` 并阻断，不能自动冒充 supporting change。
`unrelated_change`、明确 `no_touch` 或 `excluded_write_paths` 会阻断。
Immutable user acceptance 不可更新；`derived_acceptance` 只能 append。Expected paths、assumptions
和 verification plan 可在任务执行中随真实代码事实更新。

## 真正硬边界

- 所有合同路径最终规范化为仓库相对 POSIX 路径；反斜杠会转换为 `/`，绝对路径、drive、URI、
  NUL 和 `..` 被拒绝。
- `no_touch` 与显式 excluded path 保持确定性阻断；目录项无论是否带尾斜杠都递归匹配。
- 路径统一 Unicode NFC，并使用工作区实际大小写语义。文件系统中单一 NFD 物理路径投影为
  NFC；多个物理路径的规范化投影冲突，或 leading/trailing space、backslash 等不能无歧义表示的
  路径会 fail closed，不会合并或遗漏证据。
- Git 模式中 staged、unstaged、untracked、ignored、rename、delete 和 HEAD/branch 都进入可复算证据。
- 文件系统模式递归记录普通文件的内容 SHA-256、文件/目录权限位、目录 state 和符号链接目标，
  可检测文件与目录的新增、修改、删除和权限变化；空目录的增删/重命名也不会丢失；
  非空目录新增/删除已有 changed descendant 时，`actual_changed_files` 抑制重复的父目录项，但基线仍保留
  所有目录 state+mode；空目录增删、目录 chmod 或类型变化仍直接报告目录路径；
  它没有 Git staged/ignored/commit/branch/HEAD 分类，也不推断 rename，重命名表现为旧路径删除与新路径新增；
  符号链接不跟随，链接外部目标的内容不在工作区覆盖内。
- Filesystem 模式对整个工作区扫描；遇到 FIFO、socket、device 等无法建立可复算普通 entry
  证据的特殊节点时 fail closed。Git 模式的普通 actual diff 仍以 Git 可枚举实体为合同；仅对显式
  `no_touch`/`excluded_write_paths` hard boundary 执行有界物理特殊节点扫描，命中时 fail closed。
- Git 模式使用 ignore 语义，cache、coverage、build output、tmp、`__pycache__` 以及 Managed Workflow 的
  `codex_context`/`codex_artifact` 等 volatile ignored 文件从源码 Scope 中排除；后两者由
  Context/Artifact 的独立完整性合同管理，不会被误报成本任务源码 Diff。
- 文件系统模式没有 Git ignore 语义，因此递归观测普通 cache、build、tmp、`node_modules` 等目录。
  它始终剪枝 `.git`/`.hg`/`.svn` 元数据；若显式 `no_touch`/excluded 与这些不可观测元数据
  相交，基线会 fail closed，而不是静默放行。Runtime 自有的工作区顶层 `codex_context`/`codex_artifact` 默认剪枝；
  它们与明确硬边界相交时则继续扫描和指纹化，变化仍确定性阻断。
  VCS/runtime 段名识别同样遵循已探测的工作区大小写语义。
- 每个 Session 独立保存并使用原子替换与 CAS；同一工作区允许多个独立 Session。

文件系统基线的 `audit_coverage` 会明示标记 `filesystem_snapshot`、`content_fingerprint`、
`mode`、`directory_state`、`symlink` 和 `all_non_runtime_files`，同时标记 `runtime_metadata_excluded`、
`vcs_metadata_excluded`、`volatile_ignored_excluded=false` 以及 Git status/HEAD/branch/rename 不可用；
调用方不得把该模式解释为具有 Git 证据。

以上 HEAD/branch reconciliation 只适用于 Git 模式。HEAD 改变不会自动失败。Runtime 计算 baseline
HEAD 到 current HEAD 的真实 Git diff；同分支且
baseline 为 current ancestor 时记录 `head_reconciliation=fast_forward` 并继续。
`branch_changed|divergent_history` 不会把陌生 Diff 自动分类成 `required_support`，而是返回
`unverified/workspace_drift_requires_reconciliation` 与 `suspicious_changed_files`，保留 Session
等待确定性 reconciliation。只有同分支 fast-forward 会令 `head_reconciled=true`；
`branch_changed|divergent_history|legacy_branch_unknown` 均保持 false/unverified。无法读取 baseline
commit 或真实 Git 状态时同样保持不可验证。

## 同仓并发写冲突

多个 Direct Scope Session 可以同时存在。真正开始写入时，通过 `register-active-writes` 登记当前
具体文件集合；这是 repository-scoped 原子并发 ownership 记录，不是路径 ACL、用户授权或
expected-path gate。登记会绑定 `owner_identity`、`updated_at`、`expires_at` 和 1–3600 秒的有界
lease；相同 owner 重登记即 heartbeat。不同具体文件返回 `write_set_registered/continue`；只有
两个 live lease 登记同一文件才返回 `path_conflict/serialize`。`unregister-active-writes`、Session
close 和 lease 到期都会释放 ownership；崩溃遗留 Session 不会永久占锁。`expected_write_paths` /
roots 不参与该冲突判定。

## Advisory write roots

`expected_write_roots` are planning hints only. They never automatically map
every descendant to `requested_change`; an exact expected file, a deterministic
test/generated category, or an execution-after `change_scope_map` rationale is
still required. This prevents a broad repository root from laundering an
unrelated source or configuration edit.

## Legacy Session migration

An integrity-valid pre-v5 Scope Session is normalized in memory before use. The
migration accepts only the exact legacy `session_id`, validates the legacy
integrity digest, Dirty snapshot hash, per-path patch hashes and baseline shape
before removing retired authorization/receipt fields and initializing empty
runtime write leases. A missing legacy baseline branch is
never guessed from a matching commit alone: final audit reports
`legacy_branch_unknown` until `update-session` receives a
`reconciled_baseline_branch` that exactly matches live Git while `HEAD` still
equals the recorded baseline. The next ordinary CAS update persists the
canonical v5 record atomically.

Legacy contracts are allowlisted into semantics v3, so dirty waivers, path or
expansion authorizations, decision receipts, and change budgets are discarded.
Legacy tracked Dirty states keep their original baseline-HEAD patch
fingerprints; untracked and ignored states are converted from their recorded
content identity. The runtime therefore preserves the task-start baseline
without recapturing later task edits or falsely reporting untouched legacy
Dirty files as new changes.

If an older snapshot pruned an explicit `no_touch`/excluded volatile root and
therefore has no task-start content fingerprint, the hard boundary remains
fail-closed. A timestamp is not accepted as proof that protected content stayed
unchanged; only a canonical fingerprinted baseline or removal of a non-user
boundary through the normal contract update can reconcile it.

A semantics-v4 `final` audit closes the Scope Session only after the result is
`in_scope`, Verification is `pass`, the opaque pre-close receipt binds all
immutable user acceptance evidence, and an explicit completion result exists.
Final acceptance evidence is created from the atomically persisted verified
completion record after close, never from a caller-selected deferred criterion.
Legacy semantics-v3
Sessions retain the prior in-scope close rule. Blocked or unverified final
attempts keep the Session active without replacing the task-start baseline.

The persisted-session contract is enforced by
`git_scope.py::_validate_session_invariants`; `scope-contract.schema.json`
describes the task-intent contract nested inside that session, not the complete
v5 persistence envelope.

## CLI

```bash
python3 scope_guard.py create-session \
  --workspace-root <existing-directory> --input-file <scope.json>

python3 scope_guard.py update-session \
  --scope-session-id <id> --input-file <updated-scope.json>

python3 scope_guard.py register-active-writes \
  --scope-session-id <id> --input-file <write-paths.json>

python3 scope_guard.py unregister-active-writes \
  --scope-session-id <id> --input-file <owner.json>

python3 scope_guard.py audit-diff \
  --scope-session-id <id> --input-file <final-map.json>
```

`--workspace-root` 是规范参数。`--repository-root` 仅作向后兼容别名，行为完全相同。传入有可验证
HEAD 的 Git worktree 内目录时，Runtime 使用 worktree 根并选择 `workspace_mode=git`；未属于
Git worktree 的普通已存在目录保留该精确目录为边界并选择 `workspace_mode=filesystem`。有效但
HEAD 尚未出生的 worktree 同样使用其 worktree 根的文件系统模式。若祖先存在 Git metadata 却无法验证
worktree 根，Runtime fail closed，不会将损坏或歧义状态降级为普通目录。不存在的路径或非目录路径仍会被阻断。

Runtime 不提供 Dirty File、单路径或范围扩张的预写批准命令。

## Runtime deployment

UTF-8 source of truth 是 `scope_guard.py.source` 与 `git_scope.py.source`；同名 `.py` 是
SafeNet-compatible 机械物化副本。Runtime Foundation 中的两份同名文件继续由
`scripts/sync_scope_guard_runtime.py` 物化，`--check` 验证四份运行内容一致，并同步核对
authoritative Scope 测试投影与该同步脚本自身的运行投影。Verification Gate Core 由
Wizard routing runtime 的十二项固定投影单独拥有，不在这里重复声明。

最低验证：

```bash
python3 scripts/sync_scope_guard_runtime.py --check
python3 scripts/run_wizard_scope_lock_selftest.py
python3 test/test_wizard_scope_lock.py
```
