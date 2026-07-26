# Healthcheck

## Purpose

按模式检查 `Mouse Skill` 本地仓库健康状态、版本索引、task wizard / control plane 覆盖、prompt pack、自检、cluster audit，以及当前 `CODEX_HOME` 安装一致性。

## Use When

- 修改 `Mouse Skill` 后需要做本地收口。
- 安装前确认仓库和临时安装是否完整。
- 需要检查当前 Codex 运行时的已安装 skill 是否和当前 `release/V*` 分支一致。
- 需要给其他 Codex 一个最小、可复现、可结构化读取的健康检查 prompt。

## Variables

无。

## Prompt

你现在在 `example-org/mouse-skill` 仓库根目录工作。

通过 `$wuyong-task-wizard` 直接描述健康检查目标进入。wizard 不显示固定公开菜单；健康检查是 Instruction Analysis 推断出的内部 route template，不新增独立公开入口，也不要让用户选择内部 skill 名称。

一级路由公共能力必须是：

- `wuyong-task-context`
- `wuyong-context-budgeter`
- `wuyong-habit-lite`
- `wuyong-correction-memory`

健康检查二级路由未确定前，`wuyong-skill-auditor` 只能写 `conditional-pending`。真正运行 audit / checks 后，才可以把 `wuyong-skill-auditor` 标为 `used`，并必须附上命令结果证据。`scripts/*` 命令不是 skill，只能记录为 command evidence。

HEALTHCHECK_DELEGATION_POLICY：`lite`、`full` 和 `ultra` 只表达对
`parallel-independent` work units 的并行偏好，不声明固定 agent 数量、并发 floor、full pool
或持续补位合同。只有工作单元确实独立、ownership 无冲突且宿主提供真实 delegation 能力时
才并行；否则自动由单 agent 连续执行 healthcheck，不得仅因缺少 subagent 或旧 cleanup /
slot 状态而阻断。只有用户显式设置 `real_parallel_required=true` 时，缺少至少两个真实、
独立、时间重叠且 ownership 无冲突的 assignment 才报告 `blocked`；每个 assignment 必须
有唯一 `assignment_id` 和真实 `runtime_agent_id` 或 `spawn_call_id`。Agent evidence 只证明
委派发生，不能替代 healthcheck 命令结果或 Verification Gate。

平台未知时，先用中文编号确认：

```text
请选择运行平台：

1. macOS
2. Windows 11
3. Linux
4. 多个平台都需要
```

请选择健康检查范围：

```text
1. 快速检查
   检查版本索引、skill-map、cluster audit 和基础 prompt/selftest 覆盖；不检查当前 CODEX_HOME 安装。

2. 当前 Codex 安装一致性检查
   检查当前 CODEX_HOME 下已安装 skill 是否和当前 release 分支中的 VERSION 与文件内容哈希一致。

3. 完整检查
   运行 deterministic 全量自检、prompt pack 渲染、自检脚本和 cluster audit；不做临时安装。

4. 完整检查 + 临时安装
   使用临时 CODEX_HOME 做安装烟测，再运行完整 deterministic 检查。
```

macOS / Linux 命令矩阵：

```bash
# 1. 快速检查
python3 scripts/run_all_checks.py --mode quick --format json --summary-only

# 2. 当前 Codex 安装一致性检查
python3 scripts/run_all_checks.py --mode current-install --format json --summary-only

# 3. 完整检查
python3 scripts/run_all_checks.py --mode full --format json --summary-only

# 4. 完整检查 + 临时安装
python3 scripts/run_all_checks.py --mode full-install --format json --summary-only

# 兼容旧入口仍可用，但 task-wizard 应优先使用 --mode：
# python3 scripts/wuyong_skill_versions.py verify --check-installed
# python3 scripts/run_all_checks.py --include-current-install --format json --summary-only
# python3 scripts/run_all_checks.py --include-install --format json --summary-only
```

Windows 11 命令矩阵：

```powershell
# 1. 快速检查
py -3 scripts\run_all_checks.py --mode quick --format json --summary-only

# 2. 当前 Codex 安装一致性检查
py -3 scripts\run_all_checks.py --mode current-install --format json --summary-only

# 3. 完整检查
py -3 scripts\run_all_checks.py --mode full --format json --summary-only

# 4. 完整检查 + 临时安装
py -3 scripts\run_all_checks.py --mode full-install --format json --summary-only

# 兼容旧入口仍可用，但 task-wizard 应优先使用 --mode：
# py -3 scripts\wuyong_skill_versions.py verify --check-installed
# py -3 scripts\run_all_checks.py --include-current-install --format json --summary-only
# py -3 scripts\run_all_checks.py --include-install --format json --summary-only
```

轮询或对话内展示必须优先使用 `--summary-only`。如需完整 JSON，先重定向到日志 / artifact 文件，再只提取 `status`、`summary`、`failed_checks` 和必要的失败名称；Windows PowerShell 不要对 `Get-Content` 行对象直接执行 `ConvertTo-Json`。

如果使用 `scripts/run_all_checks.py --mode`，模式对应关系如下：

- `--mode quick`
- `--mode current-install`
- `--mode full`
- `--mode full-install`

`--include-current-install` 只用于“完整检查 + 顺带校验当前安装”的高级入口；安装后的轻量一致性检查必须使用 `--mode current-install`。

输出必须包含：

- Habit Mode Status
- Progress Status
- Correction Memory Status
- Active Route Skills
- Task Context Status
- Context Budget Status
- Policy Decision Status
- Runtime Trace Status
- Verification Gate
- Closeout Sync Report
- Wuyong Task Context Footer
- Healthcheck Result Matrix

Healthcheck Result Matrix 至少包含：

- selected_healthcheck_mode
- target_platform
- commands_planned
- commands_run
- command_results
- json_result_file 或 structured_result
- CODEX_HOME
- repo_branch
- git_status_short
- registry_skill_count
- installed_skill_count
- install_drift
- failed_checks
- blocked_checks
- partial_or_unverified_items
- final_healthcheck_decision: PASS / FAIL / PARTIAL / BLOCKED / UNVERIFIED

没有实际运行命令时，不能说 PASS，只能说 pending / blocked / unverified。不要把 partial 写成 pass。

禁止做：

- 不要修改业务代码。
- 不要修改 `CONTEXT_ROOT`。
- 不要写 raw evidence 到 Markdown-only context。
- 不要 commit 或 push。
- 不要执行 force push、reset、clean、删除业务文件或任何危险操作。
