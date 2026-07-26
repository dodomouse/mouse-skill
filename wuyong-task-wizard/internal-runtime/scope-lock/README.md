# Scope Lock Runtime

本目录是 `wuyong-task-wizard` 的确定性范围守卫，不是 Skill、公开入口或认知方法。
Direct Execution 只创建仓库外临时 Scope Session，不创建任务号、`codex_context`、
`codex_artifact`、Slice Contract 或 Worktree。

## 事实链

```text
create-session
  → 真实 Git Scope Baseline
authorize-expansion
  → 显式用户授权后，在既有 Session 中记录可信 Material Expansion
authorize-path
  → 首次修改预期路径外文件前授权
audit-diff
  → 真实 Git Diff、Claim、Acceptance、Dirty Patch 和预算审计
Verification Gate
  → 命令前审计 → 执行 → 命令后重新审计
```

`git_scope.py` 使用无 Shell 拼接的 Git argv 和 `-z` 输出，记录仓库根、HEAD、staged、
unstaged、untracked、rename/delete 和任务前 Patch 指纹。所有合同路径必须是仓库相对
POSIX 路径；绝对路径和 `..` 被拒绝。大小写语义来自仓库 `core.ignorecase` 或平台，
`no_touch` 的 `vendor/` 形式递归匹配全部子路径。

最终 `actual_changed_files` 由当前 Git 状态与基线指纹计算。任务前 Dirty File 未变化时
不算本任务 Diff；被修改时默认阻断。明确目标 Dirty File只有在授权原因存在、基线
Patch 原子仍是最终 Patch 的子集时才能通过，否则返回 `needs_user_decision`。

## 修改授权

Scope Map 仅允许三种 reason：

```text
requested_change | required_support | test_for_requested_behavior
```

每项还必须声明：

```text
authorization_source:
  explicit_user_scope
  initial_scope_lock
  deterministic_test_companion
  authorized_scope_expansion
causal_evidence:
  type:
  reference:
```

普通生产源码不能仅凭 `required_support` 自动扩展。预期文件外只自动识别确定性测试伴随
文件和真实 rename pair；其他源码、公共合同、配置、新模块、依赖、构建、CI、数据库、
协议与发布文件必须在写入前获得 Material Scope Expansion 授权。创建 Session 时
`authorized_scope_expansions` 必须为空；不得让模型在初始合同中预填“已授权”。用户明确
授权后调用 `authorize-expansion`，提供非空 `authorization_reference`，授权记录写入既有
Session。随后 `authorize-path` 和 `audit-diff` 只信任 Session 中的扩围记录。

`change_budget.expected_files` 必须与初始文件集合一致；
`expected_module_roots`、`expected_module_count` 和 Material signals 都实际参与判定。
文件数量本身仍只作为风险信号。

## CLI

```bash
python3 scope_guard.py create-session \
  --repository-root <repo> --input-file <scope-lock.json>

python3 scope_guard.py authorize-expansion \
  --scope-session-id <id> --input-file <scope-expansion-authorization.json>

python3 scope_guard.py authorize-path \
  --scope-session-id <id> --input-file <path-authorization.json>

python3 scope_guard.py audit-diff \
  --scope-session-id <id> --input-file <diff-claim.json>
```

`authorize-expansion` 输入 `file`、`acceptance_id` 和可追溯的
`authorization_reference`，并检查目标是否已经发生变化，禁止“先修改、后补授权”。
扩围授权成功后仍须在实际写入前调用 `authorize-path`；后者同样检查目标是否已经变化。
`audit-diff` 比较 `actual_changed_files` 与 `claimed_changed_files`；不一致返回
`changed_file_claim_mismatch` 以及漏报和虚报文件。最终或 Verification 后审计会清理
临时 Session，关闭后的 session id 不能复用。

## Runtime 部署

canonical 文件是本目录的 `scope_guard.py` 和 `git_scope.py`。Runtime Foundation 中的
同名文件由 `scripts/sync_scope_guard_runtime.py` 物化；`--check` 必须验证 SHA-256
完全一致。`init_project_runtime.py` 复制 Runtime assets，并在 manifest 返回两个 Hash。

最低验证：

```bash
python3 scripts/sync_scope_guard_runtime.py --check
python3 scripts/run_wizard_scope_lock_selftest.py
python3 test/test_wizard_scope_lock.py
python3 scripts/verification_deployed_copy_check.py
```
