# wuyong-runtime-foundation

当前版本 `0.6` 提供同进程 Verification、真实 Git Scope Session、命令前后稳定
`task_diff_sha256` 审计、确定性输出 oracle 与不可覆盖 evidence。验证命令即使只继续改写
同一个已授权文件也会被阻断；写任务缺少任一侧指纹时 fail closed。worker result、
调用者 Changed File Claim 和 cache 都不能替代实际 Git 事实或 Verification Gate。
Material Expansion 路径和 receipt 只从实时 Scope Session 审计透传，execution contract
不能预加载；同进程 capability context 同时绑定 Scope Contract、Diff、Dirty 授权、
Scope Map 与 Change Budget。

wuyong-runtime-foundation 是 aiskill 的共享运行基础设施层。它提供 runtime core、spawn driver、worktree adapter、agent result cache 和 runner primitives，供 wizard、habit、playdown、workflow-runtime、code-map 和 codereview 按需调用。

它不是公开菜单项，不替代 `wuyong-task-wizard`，不恢复旧 Supervisor / broker / bridge / worktree scheduler，也不提供 tmux、browser、HTTP server 或 OS worker control plane。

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
