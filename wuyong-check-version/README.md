# wuyong-check-version

检查外置 Codex skill / 能力包是否有上游更新，只提示升级建议，不自动升级。

## 常用命令

```bash
python3 wuyong-check-version/scripts/check_versions.py --format text
python3 wuyong-check-version/scripts/check_versions.py --format json
python3 wuyong-check-version/scripts/check_versions.py --only superpowers
python3 wuyong-check-version/scripts/check_versions.py --only ralph-loop
```

默认检查：

- `superpowers`：从 `~/.codex/superpowers`、Codex skills 根和 profile skills 根动态发现，上游 `https://github.com/obra/superpowers`
- `cli-anything`：按 `cli-anything` / `CLI-Anything` 名称从 Codex skills、`.agents/skills`、vendor、workspace 和扩展根动态发现，上游 `https://github.com/HKUDS/CLI-Anything`
- `ralph-codex`：按 `ralph-codex`、`ralph-loop`、`ralph-interview`、`ralph-orchestrator`、`cancel-ralph` 和 `ralph-claude-*` 名称动态发现，上游 `https://github.com/JH427/ralph-codex`

额外扫描根可通过环境变量 `WUYONG_CHECK_VERSION_ROOTS` 指定，多个路径按系统路径分隔符分隔。脚本会输出 `candidate_paths` 和实际命中的 `local_path`，避免把安装位置写死在单一路径判断里。

脚本只读取 Git metadata。发现更新时会输出 `upgrade_hint`，但不会执行升级命令。

## 验证

```bash
python3 test/test_check_version_skill.py
bash wuyong-check-version/scripts/self-test.sh
```
