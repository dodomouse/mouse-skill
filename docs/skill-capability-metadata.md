---
summary: "Machine-readable Skill capability metadata contract and maintenance commands."
read_when:
  - "Maintaining Skill capability metadata, Registry projections, or sync checks."
---

# Skill Capability Metadata

`skill.capability.json` 是公开 Skill 的机器可读能力投影；它避免运行时读取长篇 Markdown。
它不是版本事实源，也不应保存普通工程方法论。

事实源优先级：

1. `wuyong-skill-versions.md` fenced JSON registry
2. 各公开 Skill 的 `VERSION`
3. 各 Skill 的 `SKILL.md` 与 canonical schema/script
4. `skill.capability.json`
5. 生成的 `registry/wuyong-skill-capabilities.json`

内部 lazy-load 能力由 `wuyong-task-wizard/internal-modules/registry.json` 登记；普通 package、
schema、validator 和 adapter 不注册成 Module。

当前公开可发现集合为 Wizard、Resume、Code Map、Architecture、Business Map、Business Knowledge
与 Workflow Runtime。Architecture、Code Map、Business Map、Business Knowledge 和 Workflow Runtime
保持 discoverable，是因为当前 Codex discovery 需要独立领域
描述才能可靠触发其确定性脚本或持久化 runtime；它们仍归一化回 Wizard 生命周期。版本审计已
内置到 `wuyong-skill-maintenance`，不再是根级公开 Skill。

Capability 必须和真实目录、版本、installer、validation command、platform support 及
source hash 一致。不得引用已删除的 Skill/Module、prompt pack 或历史 route。Windows 与 POSIX
snapshot 支持必须和 Resume、Wizard、Cluster 文档一致。

维护命令：

```bash
python3 scripts/sync_skill_capabilities_source_adapter.py.source --write
python3 scripts/validate_skill_capabilities_source_adapter.py.source --schema --sync
python3 scripts/build_skill_capability_registry_source_adapter.py.source
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
python3 scripts/wuyong_skill_versions.py verify
```

自动生成文件必须标注 generated。生成表格和 Registry 不手工维护；若检查失败，应修复
canonical source 后重建，不能修改生成结果掩盖 drift。
