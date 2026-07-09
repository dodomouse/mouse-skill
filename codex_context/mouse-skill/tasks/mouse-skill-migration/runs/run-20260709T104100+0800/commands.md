# Commands

- git -c core.quotepath=false -C D:\workspace\aiskill ls-files
- rg -n "第 1 项|第1项|固定为 6|固定 6|公开菜单现在固定|健康检查仍是第 1" prompt-packs\healthcheck.md
- rg -n "默认写入|默认只检查|--fix-codex-tui-keymap|--no-fix-codex-tui-keymap" tools.md README.md platform\windows\install.ps1
- python scripts/run_prompt_pack_selftest.py
- python scripts/sync_skill_capabilities.py --write --format json
- python scripts/build_skill_capability_registry.py
- python scripts/validate_skills.py --json
- python scripts/wuyong_skill_versions.py verify
- python scripts/validate_skill_capabilities.py
- python scripts/build_skill_capability_registry.py --check
- python scripts/run_all_checks.py --mode quick --format json