# Capability Sync

`wuyong-task-wizard` 启动时不会实时解析所有 `SKILL.md`，也不会自动写入 `skill.capability.json`。Capability metadata 是开发/发布阶段维护的机器可读补充；普通 Direct Execution 只加载 Wizard 最小入口，不读取全部 capability 或 Module 正文。

## 文件关系

- `SKILL.md`：人类和模型可读的能力说明。
- `references/`、`templates/`、`scripts/`、`README.md`：能力实现和辅助材料。
- `skill.capability.json`：机器可读 metadata，包含调度、路由、风险和验证字段。
- `metadata_sync`：记录确定性生成字段、人工字段、源文件 hash 和同步工具。
- `registry/wuyong-skill-capabilities.json`：派生索引，不是 source of truth。

`wuyong-skill-versions.md` 仍然是 repo-managed skill 的 name、path 和 version source of truth。

## 同步边界

`scripts/sync_skill_capabilities_source_adapter.py.source --write` 只更新确定性字段：

- `skill.name`
- `skill.version`
- `skill.path`
- `skill.source_of_truth`
- `routing.references`
- `routing.templates`
- `routing.selftests`
- `validation.required_files`
- `validation.commands`
- `metadata_sync.source_hashes`
- `metadata_sync.generated_fields`
- `metadata_sync.last_synced_at`
- `metadata_sync.sync_tool`

这些字段不会被脚本盲目覆盖：

- `scheduling.intent_signatures`
- `scheduling.when_to_use`
- `scheduling.when_not_to_use`
- `risk`
- `notes`
- `validation.trigger_eval_cases`

这些字段必须由维护者结合真实 skill 行为人工审核，尤其是 credentials、网络、git、commit/push、raw evidence、确认门和 trigger eval。

## 常用命令

检查全部 skill 是否同步：

```bash
python3 scripts/sync_skill_capabilities_source_adapter.py.source --check
```

只检查一个 skill：

```bash
python3 scripts/sync_skill_capabilities_source_adapter.py.source --skill wuyong-task-wizard --check
```

同步确定性字段：

```bash
python3 scripts/sync_skill_capabilities_source_adapter.py.source --write
```

同步单个 skill：

```bash
python3 scripts/sync_skill_capabilities_source_adapter.py.source --skill wuyong-task-wizard --write
```

同步后校验：

```bash
python3 scripts/validate_skill_capabilities_source_adapter.py.source --schema --sync
python3 scripts/build_skill_capability_registry_source_adapter.py.source
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
```

## Wizard 行为

Wizard 的公开合同只来自 `wuyong-task-wizard/SKILL.md`。只有自然语言意图命中窄的内部能力
route 时，内部 loader 才读取 `internal-modules/registry.json` 和对应 capability；Direct
Execution 的 module bodies loaded 必须为 0。`registry/wuyong-skill-capabilities.json` 是安装、
审计和一致性检查的生成投影，不是运行时 fallback prompt，也不允许恢复 prompt-pack 路径。

## Drift 处理

当 `SKILL.md`、`references/`、`templates/`、`scripts/` 或 `README.md` 变化后，如果没有同步 metadata，`--check` 会报告 stale。处理顺序：

```bash
python3 scripts/sync_skill_capabilities_source_adapter.py.source --write
python3 scripts/validate_skill_capabilities_source_adapter.py.source --schema --sync
python3 scripts/build_skill_capability_registry_source_adapter.py.source
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
```

如果同步后发现 risk、trigger、notes 或 scheduling 不再真实，必须人工修改对应字段，再重新运行校验。
