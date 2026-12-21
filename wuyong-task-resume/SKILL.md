---
name: wuyong-task-resume
description: 当前工程项目恢复别名；只读校验 canonical snapshot，并归一化回 Wizard preflight。
---

# wuyong-task-resume

`$wuyong-task-resume [<task_id>]` 只读恢复当前工程的一份有效快照，归一化回 `wuyong-task-wizard` 的 preflight。宿主原生 `/resume`、新任务和全局会话检索不触发本别名。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
public_execution_entry: wuyong-task-wizard
alias_mode: read-only-project-resume
```

## 只读入口

只从宿主当前 workspace 确定绝对工程根，必要时用 `git rev-parse --show-toplevel` 核对。精确的 `project_slug` 来自当前 Wizard route/checkpoint 身份或用户指定的 namespace。缺失时只询问该值，禁止扫描猜测。

```bash
python3 wuyong-task-resume/scripts/resume_task.py \
  --implementation-root <ABSOLUTE_IMPLEMENTATION_ROOT> \
  --project-slug <PROJECT_SLUG> \
  resume [--task-id <TASK_ID>]
```

- `resume` 指定任务号时只恢复该任务。省略时由同一安装根 Task Context 的 `project_context_snapshot.py` 选择，优先有效未完成任务。已有可信工作流身份时成对传入 `--current-workflow-id` 和 `--current-run-id`，单项不参与选择。无效索引项只作诊断。
- 只查看候选时把最后一行换成 `list`。只校验时换成 `validate [--task-id <TASK_ID>]`，省略任务号会校验本项目全部快照。这两个命令都不继续执行任务。

## 数据边界

遵守 `project-local-only`、`single-snapshot`、`no-global-fallback`。只经包装器读取当前工程内的以下状态。

- `codex_context/<project_slug>/` 的规范索引和 `tasks/<task_id>/snapshot/current-context.md`。
- 快照绑定且由 reader 复验的 `codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`。

不查父目录、其他工程、用户主目录、宿主配置、环境变量指定的替代根、原生会话记录、凭据或其他产物。跨账号和跨宿主恢复须已有文件访问权限，不改 ACL，不修复、迁移、删除或重写快照。必须使用[平台安全适配器](../wuyong-task-wizard/references/platform-support.md)，不可退化为先检查路径再打开。

## 交回 Wizard

1. 核对根目录、项目、任务号、快照路径和完整性。以校验载荷中的目标、范围、路由、进度、计划、决策、改动、Git 摘要、验证、阻塞、风险、下一步及证据链接为准，缺项不得凭记忆补造。
2. 包装器调用 `wizard_resume_preflight_bridge.py`。以重读工作区后的基线和受影响的验证动作继续，`not_run` 表示尚未验证。普通提交、分支和工作树变化无需确认，只有业务内容取舍不明才询问。
3. 仅 Wizard 可把完整候选快照、alias route packet、`resume-preflight` 事件与恢复所得 `revision`、`digest` 交给 `wizard_context_checkpoint.py` 做 CAS。冲突时重新恢复最新快照并合并，成功后才继续。别名和底层快照 CLI 禁止直接保存。

## 停止和报告

- `blocked` 包括工程、命名空间或工具缺失，路径非法或链接越界，无有效候选，选中快照损坏或校验失败。报告缺失路径或原始错误。缺少安全原语时返回 `unsupported secure snapshot platform`。候选同等可信且目标不同，列出项目内候选并请求明确任务号。
- 工作区、依赖或外部状态变化时标为 `partial`，交回 Wizard 复验。未运行命令为 `unverified`。报告任务、阶段、保存时间、变化和下一步，不输出私密配置或原始会话。

## 维护验证

修改本别名时运行以下检查，宿主提供 `skill-creator/scripts/quick_validate.py` 时另从实际安装根校验本目录。

```bash
bash wuyong-task-resume/scripts/self-test.sh
python3 scripts/run_task_context_selftest.py.source
python3 scripts/validate_skills.py
```

命令均须成功，且本地自测须证明 checkpoint driver 生成 v4 快照，resume、list 和 validate 前后快照字节及项目文件清单不变。历史结果不能证明当前任务通过。
