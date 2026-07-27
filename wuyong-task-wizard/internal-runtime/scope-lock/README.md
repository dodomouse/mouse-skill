# Scope Lock Runtime

本目录是 `wuyong-task-wizard` 的确定性范围守卫，不是 Skill、公开入口或认知方法。
Direct Execution 只创建仓库外临时 Scope Session，不创建任务号、`codex_context`、
`codex_artifact`、Slice Contract 或 Worktree。

## 事实链

```text
create-session
  → 真实 Git Scope Baseline
update-existing-session
  → 用户决策和扩围回执齐备后，对既有 Session 做 CAS 合同更新
authorize-expansion
  → 显式用户授权后，在既有 Session 中记录可信 Material Expansion
authorize-path
  → 首次修改预期路径外文件前授权
audit-diff
  → 真实 Git Diff、Claim、Acceptance、Dirty Patch 和预算审计
authorize-dirty-waiver
  → 用户决定接受当前内容后，把 Dirty File 当前指纹绑定到既有 Session，并记录签发时任务 Diff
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
任务开始时已存在的 ignored 文件也遵循默认阻断；只有它属于初始具体路径或递归写入根，
且用户通过 `authorize-dirty-waiver` 接受其当前完整内容后，才可按绑定指纹继续审计。
这不是 ignored/build 全局放行，文件仍进入 Changed Files、Acceptance、预算与
`no_touch` 检查。ignored 分类只取自 live Scope Session baseline；stateless
`evaluate` payload 自报的分类无效，Verification Gate 也只接受 same-process live audit
capability 绑定的投影。路径比较统一为 Unicode NFC，防止规范等价路径绕过 `no_touch`。

`expected_write_roots` 的每项必须显式声明 `recursive=true`。它是递归的初始写授权和
持续监控根：根内后代无需逐文件补做 `authorize-path`，但每个真实 Changed File 仍须
映射 Acceptance 并进入完整 Diff 审计。`no_touch` 始终优先，不能被父级
`expected_write_roots` 覆盖；目录根也不是仓库外写入、Git 发布或其他风险边界的通行证。

Scope Contract 可选携带 `primary_output`、`in_scope`、`out_of_scope`、`constraints`、
`assumptions` 和 `resolved_decisions`；旧合同无需这些字段仍然有效。Session 创建后，
`primary_goal`、`primary_output`、`acceptance`、`constraints` 和 `assumptions` 不得
静默变化。经 `authorize-expansion` 批准的新路径只能通过
`update-existing-session` 加入，同时把对应条目加入 `in_scope`、从 `out_of_scope`
移除，并追加绑定当前 `scope_session_id` 的 resolved decision。该更新重算
`scope_contract_sha256`，调用方必须用旧 Hash 做 CAS。

同一 canonical repository 只允许一个 active Scope Session；仓库级临时索引独立于调用方
选择的 `session_root`，因此改用另一个仓库外 root 也会返回
`existing_scope_session_requires_update`，不能把扩围伪装成初始范围。关闭 Session 时会
释放对应索引；索引指向的 Session 已不存在时按 stale 记录清理，索引或现存 Session
损坏时 fail closed。不同 repository 使用独立锁，可以并行创建各自 Session。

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
具体列入初始 `expected_write_paths` 的文件和递归 `expected_write_roots` 内的后代已经是
初始范围；它们不会仅因不位于业务 `expected_module_roots` 下而占用 unexpected module
budget 或触发 `outside_expected_module_roots`。模块预算只约束未被任一初始目标覆盖的
意外模块扩张；文件数量本身仍只作为风险信号。

若 Dirty Patch 无法证明保留，只有用户明确决定接受该文件的**当前完整内容**为本任务
权威版本时，才可调用 `authorize-dirty-waiver`。请求只接受：

```json
{
  "file": "path/to/file",
  "acceptance_id": "A1",
  "authorization_reference": "user-turn:...",
  "decision": "accept_current_content_as_authoritative"
}
```

该命令只适用于 Session baseline 已记录且属于初始具体路径或递归
`expected_write_roots` 的 Dirty File。普通 tracked/untracked Dirty File 仍必须在合同的
`authorized_dirty_files` 中带非空原因；baseline kind 为 `ignored` 的文件可由本命令的
精确用户决策补足该项授权，但不能改变其 ignored 分类或跳过其他审计。
`no_touch`、未知 Acceptance、非当前 Changed File 或初始范围外路径均拒绝。
回执绑定 `baseline_fingerprint`、`current_fingerprint` 和
`task_diff_sha256`，其中 task Diff 只记录签发时 provenance；只有完全相同的请求与该
Dirty File 内容状态可以幂等重放。当前 fingerprint 与回执不一致期间，旧回执失效并
fail closed；Scope Guard 是快照审计，不能证明两次 audit 之间是否出现过又恢复的中间
状态。若当前内容不是用户已接受的精确 fingerprint，必须在新的可信任务基线中让用户
基于新状态重新明确决策。其他任务文件变化不使本回执失效，仍由各自 Scope Map 和
全局 `task_diff_sha256` 审计。
删除态使用确定性的 `missing` current fingerprint，因此删除初始 ignored 目标同样可以
被精确确认，并由后续内容变化规则约束。
合法回执只让 Scope 审计以 `dirty_patch_waived_by_user` 继续，不证明原 Patch 被保留；
对外和最终验收必须明确报告 `waived_by_user`，不得改写成 `pass` 或
`original patch preserved`。

## CLI

```bash
python3 scope_guard.py create-session \
  --repository-root <repo> --input-file <scope-lock.json>

python3 scope_guard.py authorize-expansion \
  --scope-session-id <id> --input-file <scope-expansion-authorization.json>

python3 scope_guard.py update-existing-session \
  --scope-session-id <id> --input-file <scope-contract-update.json>

python3 scope_guard.py authorize-path \
  --scope-session-id <id> --input-file <path-authorization.json>

python3 scope_guard.py authorize-dirty-waiver \
  --scope-session-id <id> \
  --input-json '{"file":"path/to/file","acceptance_id":"A1","authorization_reference":"user-turn:...","decision":"accept_current_content_as_authoritative"}'

python3 scope_guard.py audit-diff \
  --scope-session-id <id> --input-file <diff-claim.json>
```

`authorize-expansion` 输入 `file`、`acceptance_id` 和可追溯的
`authorization_reference`，并检查目标是否已经发生变化，禁止“先修改、后补授权”。
扩围授权成功后仍须在实际写入前调用 `authorize-path`；后者同样检查目标是否已经变化。
`update-existing-session` 输入旧 `scope_contract_sha256`、完整
`updated_scope_contract` 和 `resolved_decision`。新增文件必须逐一匹配当前 Session 的
扩围回执及同一 `authorization_reference`；命令不创建新 Session，不接受预载 resolved
decision，也不允许移除既有范围或静默更改核心目标。
`audit-diff` 比较 `actual_changed_files` 与 `claimed_changed_files`；不一致返回
`changed_file_claim_mismatch` 以及漏报和虚报文件。最终或 Verification 后审计会清理
临时 Session，关闭后的 session id 不能复用。

`authorize-dirty-waiver` 只能在用户决策后写入当前 Session；调用者不能在 Scope
Contract、`audit-diff` payload 或 Verification execution contract 中预载或拼装该
回执。后续审计只信任 Session 内、与该文件实时 `current_fingerprint` 一致的回执；
receipt 的 `task_diff_sha256` 保留签发 provenance，当前完整任务 Diff 另行审计。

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
