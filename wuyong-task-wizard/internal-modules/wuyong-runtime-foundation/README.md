# wuyong-runtime-foundation

当前版本 `0.8` 提供同进程 Verification、真实 Git Scope Session、命令前后稳定
`task_diff_sha256` 审计、确定性输出 oracle 与不可覆盖 evidence。验证命令即使只继续改写
同一个已授权文件也会被阻断；写任务缺少任一侧指纹时 fail closed。worker result、
调用者 Changed File Claim 和 cache 都不能替代实际 Git 事实或 Verification Gate。
Material Expansion 路径和 receipt 只从实时 Scope Session 审计透传，execution contract
不能预加载；同进程 capability context 同时绑定 Scope Contract、Diff、Dirty 授权、
Scope Map 与 Change Budget。

Scope 合同中，`expected_write_roots` 是显式递归初始授权和持续监控根，但不能覆盖根内
`no_touch`；具体 initial `expected_write_paths` 和递归根内后代不会仅因位于业务 module
roots 外而占用 unexpected module budget。用户接受 Dirty File 当前完整内容后签发的
`authorize-dirty-waiver` receipt 必须绑定 baseline/current fingerprint，并保留签发时
`task_diff_sha256` provenance；被 waiver 文件内容变化会使回执失效，其他文件变化仍由
各自 Scope Map 和全局 task Diff 审计。Verification 只信任 live audit receipts，拒绝
caller 预载；该 waiver 必须报告 `waived_by_user`，不能描述为原 Patch 已保留或
Verification `pass`。

wuyong-runtime-foundation 是 aiskill 的共享运行基础设施层。它提供 runtime core、spawn driver、worktree adapter、agent result cache 和 runner primitives，供 wizard、habit、playdown、workflow-runtime、code-map 和 codereview 按需调用。

它不是公开菜单项，不替代 `wuyong-task-wizard`，不恢复旧 Supervisor / broker / bridge / worktree scheduler，也不提供 tmux、browser、HTTP server 或 OS worker control plane。

`runtime init-run` 生成 `run_id`；持久化非 dry-run plan 生成
`spawn_request_id` / `assignment_id`，调用方在 bind 前登记 `result_reference`。
这五个已登记字段是 authoritative binding；dry-run identity 不可 bind。调用方先完成
Foundation bind，再镜像上层 ledger。result 精确匹配五字段，且 runtime identity 在
dispatch/reattach/terminal/result 全程严格二选一。

bind 失败时上层零执行、零镜像。ingest 先通过 Foundation CAS，失败时保留既有 inflight
assignment 供 reconciliation，但不得新增 completion/cache。相同 bind 只在 inflight
期间幂等；result replay 必须重放原始 incoming JSON bytes，规范化存档不能替代它。任一
mismatch 或 legacy unbound inflight/result 都 fail closed。终态后仅
`runtime_agent_id` 可串行复用；`spawn_call_id` 全局唯一。

## 初始化当前项目 runtime root

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/init_project_runtime.py \
  --implementation-root <IMPLEMENTATION_ROOT> \
  --context-root <IMPLEMENTATION_ROOT>/codex_context \
  --artifact-root <IMPLEMENTATION_ROOT>/codex_artifact \
  --format json
```

初始化后：

- code root：`<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/`
- artifact root：`<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/`
- CLI：`python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py <subcommand>`
- Scope Guard：初始化 manifest 必须返回 `scope_guard.py`、`git_scope.py` 的 SHA-256；部署 Hash 与 canonical 源必须一致。

建议所有非 init 命令显式传入统一 runtime root：

```bash
python3 <IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/foundationctl.py \
  --runtime-root <IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime \
  runtime show --run-id <run_id> --format json
```

`codex_context` 只放 deterministic runtime code、schema、模板、manifest 和自检夹具；raw evidence、worker result、logs、test output 和 large JSON dump 必须进入 `codex_artifact/aiskill-runtime/`。

## 验证

```bash
bash wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/self-test.sh
python3 scripts/sync_scope_guard_runtime.py --check
python3 scripts/verification_deployed_copy_check.py
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
```
