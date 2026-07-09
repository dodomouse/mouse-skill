# Skill Capability Selftest

`scripts/run_skill_capability_selftest.py` 使用临时 synthetic 仓库验证 capability tooling 的失败路径，不访问真实项目、不联网、不调用 LLM。

覆盖范围：

- 缺少 `skill.capability.json` 会失败。
- capability name/path/version 与 registry 或 `VERSION` 不一致会失败。
- 多个 public entry 会失败。
- 公开入口不是 `wuyong-task-wizard` 会失败。
- 内部 skill 被标为 public menu visible 会失败。
- registry build 后 `--check` 通过。
- 修改 capability 后 `--check` 能发现 drift。
- trigger eval 缺少 should_trigger 会失败。
- routing matrix 引用不存在 skill 会失败。
