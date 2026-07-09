---
name: wuyong-check-version
description: 当用户需要检查外置 Codex skill 或外部能力包是否存在上游更新，并只提示升级建议、不自动升级时使用。
---

# wuyong-check-version

外置 skill 版本检查入口，用于检查 `superpowers`、`cli-anything`、`ralph-codex` / `ralph-loop` 等不在本仓库 vendor 的第三方 skill / 能力包是否落后于上游。

## 优先入口

- 优先运行 `python3 wuyong-check-version/scripts/check_versions.py --format text`。
- 需要机器可读结果时运行 `python3 wuyong-check-version/scripts/check_versions.py --format json`。
- 只检查单项时使用 `--only superpowers`、`--only cli-anything`、`--only ralph-codex` 或 `--only ralph-loop`。

## 核心约束

- 本 skill 只读取本机安装路径和公开上游 Git metadata。
- 本 skill 不把安装位置固定到单一路径。默认从 `~/.codex/skills`、`~/.agents/skills`、`$CODEX_HOME/skills`、Codex profile skills、vendor / workspace 根以及 `WUYONG_CHECK_VERSION_ROOTS` 扩展根按 skill 名称和别名动态发现。
- 本 skill 可以联网执行只读 `git ls-remote`。
- 本 skill 不执行升级，不运行 `git pull`、`npx skills add`、安装脚本或删除旧版本。
- 第三方 skill 不得复制进本仓库；外部来源只记录在 `EXTERNAL_SKILLS.md`、`upstream-audits/` 或 `external-projects/`。
- 如果无法访问上游，只能报告 `upstream_unreachable`，不能猜测有更新。
- 如果动态候选路径都不存在，只能报告 `not_installed`，不能提示“可升级”。
- 如果本地不是 Git repo 或无法读取版本，只能报告 `unknown_local_version`。

## 标准流程

1. 确认用户要检查的外置 skill 名称；未指定时检查默认集合。
2. 运行脚本并优先查看 `status`、每个 target 的 `status`、`local_head`、`remote_head` 和 `upgrade_hint`。
3. 如果 `status=update_available`，只把升级命令作为建议交给用户确认。
4. 如果 `status=upstream_unreachable`，报告网络或上游不可达，不写成已验证无更新。
5. 如果用户要求实际升级，必须作为新的明确任务处理，并遵守对应外部 skill 的安装来源和授权边界。

## 状态定义

- `up_to_date`：本地 Git HEAD 与上游默认分支 HEAD 一致。
- `update_available`：本地 Git HEAD 与上游默认分支 HEAD 不一致，且上游 HEAD 可确认。
- `not_installed`：所有动态候选路径都不存在，未发现本地安装路径。
- `unknown_local_version`：发现路径但无法确认本地 Git HEAD。
- `upstream_unreachable`：本地可读，但上游 metadata 不可达或检查被 `--no-network` 禁用。
- `check_error`：检查过程出现未预期错误。
- `partial`：仅用于顶层汇总，表示多个目标混合出现最新、未安装或不可达等状态，需查看各 target 明细。

## 验证证据

- 最低验证命令：`python3 test/test_check_version_skill.py`。
- skill 自检命令：`bash wuyong-check-version/scripts/self-test.sh`。
- 通过证据：测试输出显示所有用例通过，或脚本 JSON 中每个目标都有明确状态。
- 不能作为证据：未执行的升级计划、未核验的上游版本猜测、角色扮演 checklist。
