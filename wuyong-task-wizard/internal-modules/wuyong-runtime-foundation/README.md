# wuyong-runtime-foundation

当前版本 `0.2` 将可复用的 `runtime_agent_id` 与逐次派发的唯一 `assignment_id` 分离，使事件驱动 refill 可以安全复用 idle agent thread，同时保持结果去重和真实 delegation evidence。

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
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
```
