---
name: wuyong-task-resume
description: 当前工程项目恢复别名；只读校验 canonical snapshot，并归一化回 Wizard preflight。
---

# wuyong-task-resume

`wuyong-task-resume` 是工程本地任务恢复别名，不替代各宿主原生 `/resume`。它从当前工程
的 `codex_context`（跨宿主稳定的工程本地运行目录名）恢复任务语义和执行现状，然后回到
`wuyong-task-wizard` 的 resume/preflight 生命周期继续工作。此 Skill 是恢复别名，
不是第二套任务入口、状态引擎或会话存储。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - claude-opus
  - gemini
  - stronger-successor-models
weak_model_compatibility: best-effort
public_execution_entry: wuyong-task-wizard
alias_mode: read-only-project-resume
```

它是唯一公开的工程项目恢复 alias；公开任务执行入口仍只有
`wuyong-task-wizard`。Alias 只负责读取和校验，不能获得 checkpoint write authority。

## 版本历史与架构叙事

版本历史与集群架构见 `../README.md` 和 `../WUYONG_SKILL_CLUSTER.md`。本文件只维护
`project-local-only`、`single-snapshot`、`no-global-fallback` 的当前恢复合同。

## 优先入口

只调用本 Skill 自带的只读包装器：

```bash
python3 wuyong-task-resume/scripts/resume_task.py \
  --implementation-root <ABSOLUTE_IMPLEMENTATION_ROOT> \
  --project-slug <PROJECT_SLUG> \
  resume [--task-id <TASK_ID>]
```

包装器只委托同一安装根中的 canonical 工具：

```text
../wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/project_context_snapshot.py
```

不要在本 Skill 中实现任务选择、快照解析、快照校验或状态迁移的第二份逻辑。

## 核心约束

- 将当前工程的绝对 `IMPLEMENTATION_ROOT` 和 exact `project_slug` 作为必填输入；
  可选输入只有 `task_id`。`project_slug` 必须来自当前 Wizard route/checkpoint
  identity 或用户明确给出的项目 namespace，不得扫描或猜测；`task_id` 的格式与省略时
  的安全选择规则完全由 canonical 工具决定。
- 只允许读取
  `<IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md`
  、canonical 工具在同一 project namespace 下维护的工程本地索引，以及快照绑定并由
  canonical reader 复验的
  `<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json`。
  Alias 不得读取未被快照绑定的其他 artifact。
- 不扫描父目录寻找其他 `codex_context`，不使用环境变量替代
  `IMPLEMENTATION_ROOT`，不读取 `HOME`、`CODEX_HOME`、`CLAUDE_CONFIG_DIR`、`GEMINI_CLI_HOME`、
  `~/.codex`、`~/.claude`、`~/.gemini`、`$HOME/.wuyong/task-context` 或任何全局 fallback。
- 不读取或复制原生宿主（Codex / Claude Code / Gemini）session transcript、认证信息、token、cookie 或用户配置。
- 不声称改变原生 `/resume`；原生命令仍按 Codex / Claude Code / Gemini 各自的会话机制运行。
- “跨账号 / 跨宿主”指不同 Codex / Claude Code / Gemini 登录或 profile 在同一受支持平台文件身份可访问的当前工程中
  恢复。不同 OS 用户仍需由仓库所有者配置 ownership/ACL；本 Skill 不自动放宽
  `codex_context` 权限，权限可读也不代表平台安全原语已满足。
- 恢复操作只读。不得借恢复入口修复、迁移、删除或重写快照；需要写新 checkpoint
  时，必须先归一化回 Wizard，由其 preflight 使用恢复载荷中的 revision/digest 执行
  `wizard_context_checkpoint.py` 的 `resume-preflight` event 与 CAS。Alias 内不得调用 `save`。
- `codex_context` 为符号链接且解析后越出工程根时必须拒绝。
- `HOME`、`CODEX_HOME`、`CLAUDE_CONFIG_DIR`、`GEMINI_CLI_HOME`、`TASK_CONTEXT_ROOT`、原生 session 和全局 task records 只可由
  用户显式选择的 legacy compatibility / 迁移审计流程处理；它们永远不是本 Skill 的
  active resume source 或 fallback。

## 平台安全边界

canonical snapshot 内核支持两套已验证的安全存储 adapter：macOS/Linux 使用 POSIX
`dir_fd`、`O_NOFOLLOW`、directory `flock` 和 anchored replace；Windows 使用
verified-parent handles、reparse-point rejection、named mutex 和 handle-based atomic
replace。两者都以固定父目录身份完成路径校验、锁定、读取和替换，避免
check-then-open、symlink 或 reparse-point swap。

只有缺少任一平台所需原生安全原语时才返回
`unsupported secure snapshot platform` 并标记 `blocked`；即使文件可读，也不得退化
为普通 `Path.resolve()` 后再打开。

## 标准流程

1. 从宿主提供的 workspace root 确定当前工程根，并转换为绝对路径。只有在需要确认
   当前 Git 工程根时才执行只读 `git rev-parse --show-toplevel`；不得跨工程猜测。
2. 从当前 Wizard route/checkpoint identity 获取 exact `project_slug`。若没有可信
   identity，向用户请求最小 project namespace；不得遍历项目目录猜测。
3. 确认 `<IMPLEMENTATION_ROOT>/codex_context` 存在且解析后仍位于工程根内。
4. 用户给出任务号时传入 `--task-id`。未给出时，由 canonical 工具按 deterministic
   dominance 自动选择：active valid lease matching workspace > current workflow/run identity
   > current branch/worktree match > latest valid incomplete snapshot。没有未完成任务时选择
   latest valid snapshot。只有两个候选同等可信且继续会产生明显不同业务结果时才询问。
5. 运行 `resume`，并消费 canonical 工具返回的恢复载荷。恢复载荷必须覆盖目标、范围、
   route、当前阶段、完成与未完成进度、计划、关键决策、修改文件、Git/diff 摘要、
   已运行验证及结果、blocker、风险、下一动作和证据链接。
6. 核对载荷的 implementation root、project slug、task id、快照路径和完整性状态。任何跨工程路径、
   缺失字段、损坏快照或校验失败都停止，不凭记忆补造。
7. 将有效载荷作为 `wuyong-task-wizard` 的 resume/preflight 输入。canonical reader 自动
   重读当前 Git/workspace，reconcile 正常 commit、branch 与 dirty drift，刷新 preflight
   内存 baseline，并生成明确标为 `not_run` 的受影响验证计划。普通 drift 不建立确认 gate；
   只有无法确定应保留哪份业务内容时才询问，计划未真实执行前不得声称已经复验。
   Alias 必须调用 canonical `wizard_resume_preflight_bridge.py`，输出 `not_run` verification
   actions 与 CAS-bound checkpoint update action。损坏 inventory entry 仅作为 diagnostics；
   coherent workflow/run identity 必须 both-or-neither，半对不参与 dominance。
8. Resume alias 返回后，由 Wizard preflight 生成完整候选 snapshot，并把 alias route
   packet、`resume-preflight` event、`revision` 与 `digest` 交给 checkpoint driver。CAS 冲突时重新
   `resume` 最新快照并合并，不得覆盖并发进度。只有 checkpoint 成功后才继续执行。
   新任务由 checkpoint driver 执行 exclusive create；后续更新一律使用
   revision+digest CAS。Alias 和低层 snapshot CLI 都不得直接保存。
9. 向用户报告恢复的任务、当前阶段、最后保存时间、下一步和任何 drift；不要倾倒原始
   transcript 或私密配置。

## 只读辅助命令

```bash
# 列出当前工程内的候选任务
python3 wuyong-task-resume/scripts/resume_task.py \
  --implementation-root <ABSOLUTE_IMPLEMENTATION_ROOT> \
  --project-slug <PROJECT_SLUG> list

# 校验指定任务或 canonical 工具选中的当前任务
python3 wuyong-task-resume/scripts/resume_task.py \
  --implementation-root <ABSOLUTE_IMPLEMENTATION_ROOT> \
  --project-slug <PROJECT_SLUG> \
  validate [--task-id <TASK_ID>]
```

这些命令不得产生 checkpoint。exclusive create 和 CAS replacement 只属于 Wizard
委托的 checkpoint driver 合同，不属于本恢复别名。Alias 返回的 revision/digest 是
Wizard preflight 的 CAS 输入，不是允许 alias 写入的授权。

## 停止与报告

- 工程根不是绝对路径、工程不存在、`project_slug` 缺失/非法、`codex_context`
  不存在或越界：`blocked`。
- sibling Wizard 或 canonical 工具未安装：`blocked`，报告缺失的精确路径。
- 缺少 POSIX 或 Windows secure snapshot adapter 所需原生安全原语：`blocked`，报告
  `unsupported secure snapshot platform`，不得启用弱化 fallback。
- 没有候选任务：`blocked`，说明当前工程没有可恢复快照；不得转向全局目录搜索。
- 多个候选不能按安全规则唯一确定：`blocked`，列出项目内候选并请求明确 `task_id`。
- 快照损坏、schema/完整性校验失败或路径不属于当前工程：`blocked`。
- 快照可读但工作树、依赖或外部状态已变化：`partial`，交给 Wizard preflight 处理
  drift，不把历史状态冒充为当前验证。
- 未实际运行恢复/校验命令时只能写 `unverified`。

## 反合理化规则

| 常见跳步理由 | 必须遵守的现实约束 |
| --- | --- |
| “全局目录里也有同一任务” | 跨账号恢复的 source of truth 只能是当前工程 `codex_context`。 |
| “可以直接读 Markdown，不必走工具” | 任务选择、校验和 schema 由 canonical 工具统一执行。 |
| “恢复只是读取，不必校验路径” | 仍须防止错误工程和符号链接把读取引向工程外。 |
| “旧会话里记得进度” | 会话记忆不是工程快照 evidence，不得补造缺失状态。 |
| “已经拿到快照，所以任务仍然通过” | 历史验证不等于当前验证；Wizard preflight 必须检查 drift。 |
| “平台上先用普通 Path 检查也够了” | 缺少 pinned/verified parent handle 与等价锁定时必须 blocked，不能 check-then-open。 |
| “resume 后可以直接覆盖 current-context” | Alias 只读；Wizard preflight 必须携带恢复得到的 revision/digest 做 CAS。 |

## 验证证据

最低验证：

```bash
bash wuyong-task-resume/scripts/self-test.sh
python3 scripts/run_task_context_selftest.py
python3 scripts/validate_skills.py
```

成功要求命令退出码为 0，local selftest 证明 fixture 由
`wizard_context_checkpoint.py` 产生 v4 snapshot，且 resume/list/validate 前后 snapshot
bytes 和项目文件清单不变。任何命令失败或未运行时不得写 `pass`。

若当前宿主（Codex / Claude Code / Gemini）安装提供 `skill-creator/scripts/quick_validate.py`，还应从实际安装根调用
它校验本目录；不得硬编码某个登录用户的绝对路径。

包装器退出码、canonical 工具输出、已校验的 `current-context.md` 和 Wizard
resume/preflight 结果可以作为 evidence。计划、未执行清单、角色扮演、未核验的
agent 结论和原生会话记忆都不能作为恢复成功证据。

治理指标当前为 `not-yet-measured`；后续只允许用实际 trigger、恢复失败、误触发和
Verification/Review evidence 更新指标，不得凭主观印象补数。
