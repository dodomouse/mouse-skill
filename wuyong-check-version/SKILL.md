---
name: wuyong-check-version
description: 只读检查外置 Codex skill / 能力包与上游 Git 的 equal、ahead、behind、diverged 关系；只给建议，不自动升级。
---

# wuyong-check-version

`wuyong-check-version` 是独立于 habit 并发的只读版本审计能力：

```yaml
habit_mode_requirement: none
mutation_allowed: false
automatic_upgrade: false
```

它检查 `superpowers`、`cli-anything`、`ralph-codex` / `ralph-loop` 等未 vendor 的第三方能力包；不接管 wizard/workflow lifecycle。

## 调用

```bash
python3 wuyong-check-version/scripts/check_versions.py --format text
python3 wuyong-check-version/scripts/check_versions.py --format json
python3 wuyong-check-version/scripts/check_versions.py --only superpowers --format json
```

从 `~/.codex/skills`、`~/.agents/skills`、`$CODEX_HOME/skills`、Codex profile、vendor/workspace 与 `WUYONG_CHECK_VERSION_ROOTS` 动态发现安装，不固定单一路径。联网只允许只读 `git ls-remote` 与 Git ancestry 比较。

## 精确关系

成功取得本地与上游 HEAD 后必须输出 relation、ahead_count、behind_count 与 comparison basis：

| relation | 含义 | legacy `status` | `upgrade_available` |
| --- | --- | --- | --- |
| `equal` | 两个 HEAD 相同 | `up_to_date` | false |
| `ahead` | 本地仅领先 | `local_ahead` | false |
| `behind` | 本地仅落后 | `update_available` | true |
| `diverged` | 双方各有提交 | `diverged` | true |

- equal: `ahead_count=0, behind_count=0`。
- ahead: `ahead_count>0, behind_count=0`。
- behind: `ahead_count=0, behind_count>0`。
- diverged: 两个计数都大于 0；只能建议人工比较，不能直接渲染升级命令。
- `remote_head` 与 `upstream_head` 在兼容周期内双写同一 SHA。
- 无法比较时计数为 `null`，不能用 0 冒充已证明无差异。

其他 relation / legacy 映射：

- `upstream_unreachable` → `upstream_unreachable`；
- `not_git` → `unknown_local_version`；
- `not_installed` → `not_installed`；
- 未预期错误 → `check_error`。

顶层聚合优先级为 diverged、update_available、up_to_date、单一同态、partial。只有所有目标均为 equal 或 ahead，才可表述“没有外置 skill 上游更新”。

## 安全边界

- 只读取本机候选路径、Git metadata 与公开上游。
- 不执行升级，不自动升级；不运行 `git pull`、安装器、`npx skills add` 或删除旧版本。
- behind 只给 upgrade hint，等待用户另行授权；diverged 不给自动升级命令。
- 上游不可达时报告 `upstream_unreachable`，不能猜测无更新。
- 第三方内容只登记于 `EXTERNAL_SKILLS.md`、`upstream-audits/` 或 `external-projects/`，不得 vendor。
- 任何未执行的建议、猜测或角色扮演都不是版本证据。

## 输出与验证

机器输出优先查看 `relation`、legacy `status`、`local_head`、`remote_head` / `upstream_head`、ahead/behind counts、`upgrade_available` 和 `upgrade_hint`。

版本历史与架构叙事统一见 `../README.md` 与 `../WUYONG_SKILL_CLUSTER.md`。

```bash
python3 test/test_check_version_skill.py
bash wuyong-check-version/scripts/self-test.sh
```
