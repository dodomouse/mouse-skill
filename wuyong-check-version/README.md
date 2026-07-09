# wuyong-check-version

检查外置 Codex skill / 能力包是否有上游更新，只提示升级建议，不自动升级。

## 常用命令

```bash
python3 wuyong-check-version/scripts/check_versions.py --format text
python3 wuyong-check-version/scripts/check_versions.py --format json
python3 wuyong-check-version/scripts/check_versions.py --only superpowers
```

默认检查：

- `superpowers`：`~/.codex/superpowers`，上游 `https://github.com/obra/superpowers`
- `cli-anything`：`~/.codex/vendor/initCodex/CLI-Anything` 或 `~/.codex/skills/cli-anything`，上游 `https://github.com/HKUDS/CLI-Anything`
- `ralph-codex`：常见本地路径， 上游 `https://github.com/JH427/ralph-codex`

脚本只读取 Git metadata。发现更新时会输出 `upgrade_hint`，但不会执行升级命令。

## 验证

```bash
python3 test/test_check_version_skill.py
bash wuyong-check-version/scripts/self-test.sh
```
