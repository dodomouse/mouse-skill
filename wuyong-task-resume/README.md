# wuyong-task-resume

`wuyong-task-resume` 是工程本地任务恢复别名。它只从当前绝对
`IMPLEMENTATION_ROOT` 的显式 `project_slug` namespace：
`codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md`
读取并校验任务状态，并复验该快照绑定的 canonical
`codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`，
然后把恢复
载荷交回 `wuyong-task-wizard` 的 preflight 生命周期。

它是唯一公开的工程项目恢复 alias，但不是第二个任务执行入口；公开执行入口仍只有
`wuyong-task-wizard`。它也不替代或重定向 Codex 原生 `/resume`。默认不得读取
`HOME`、`CODEX_HOME`、`TASK_CONTEXT_ROOT`、账号私有 session 或其他工程。

这里的“跨账号”是 Codex 登录/profile 切换，前提是同一 OS 文件身份仍能访问工程。
安全内核支持 macOS/Linux 的 POSIX `dir_fd`、`O_NOFOLLOW`、directory `flock` 和
anchored replace，也支持 Windows 的 verified-parent handles、reparse-point rejection、
named mutex 和 handle-based atomic replace。只有缺少对应 adapter 所需安全原语的平台
才返回 `unsupported secure snapshot platform` 并 blocked；不得退化为 check-then-open。
不同 OS 用户之间的共享还需要仓库所有者另行配置 ownership/ACL，本 Skill 不修改权限。

## 使用

用户公开调用保持 `$wuyong-task-resume [<task_id>]`。宿主从当前 workspace 解析绝对
`IMPLEMENTATION_ROOT` 与 canonical `project_slug`，再调用下列内部 wrapper；用户无需
记忆或手工填写这两个实现参数。

```bash
python3 wuyong-task-resume/scripts/resume_task.py \
  --implementation-root <ABSOLUTE_IMPLEMENTATION_ROOT> \
  --project-slug <PROJECT_SLUG> \
  resume [--task-id <TASK_ID>]
```

`project_slug` 必须来自当前 Wizard route/checkpoint identity 或用户明确提供的项目
namespace，不得扫描其他工程。省略 `task_id` 时，canonical reader 按以下 dominance 自动选择：
显式 task id > 当前 workspace 的 active valid lease > 当前 workflow/run identity > 当前
branch/worktree 匹配 > 最新有效未完成快照。只有同等可信候选会导致明显不同业务结果时才询问。
恢复时自动重读 Git/workspace；可解释的 commit、branch 或 working-tree drift 会刷新
Wizard preflight 的内存 baseline，并生成 `execution_status=not_run` 的受影响验证计划。
该计划必须随后真实执行，Resume 不伪称已经复验；普通 drift 不阻断命令或要求重复确认。
Alias 调用 Task Context 的 deterministic preflight bridge，把 canonical preflight 转换为
`not_run` 的可执行 verification actions 与 revision/digest 绑定的 checkpoint update action。
损坏 inventory entry 只进入 diagnostics，不阻断唯一有效 candidate；workflow/run identity 必须
成对提供，半对不会获得 dominance。
恢复包装器保持只读。返回 Wizard 后，preflight 才可把 alias route packet、
`resume-preflight` event 与恢复结果中的 revision/digest 交给
`wizard_context_checkpoint.py`；CAS 冲突必须重新恢复并合并，
不得覆盖并发进度。新任务由 checkpoint driver 执行 exclusive create；Alias 和低层
snapshot CLI 都不得直接保存。

`HOME`、`CODEX_HOME`、`TASK_CONTEXT_ROOT`、原生 session 和全局 task records 仅属于
用户显式选择的 legacy compatibility / 迁移审计，不是 active resume source，也不允许
fallback。该 Skill 不替代或重定向 Codex 原生 `/resume`。

## 验证

```bash
bash wuyong-task-resume/scripts/self-test.sh
python3 scripts/run_task_context_selftest.py
python3 scripts/validate_skills.py
python3 scripts/run_skill_slimming_selftest.py
```
