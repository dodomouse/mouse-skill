# Capability Sync

`wuyong-task-wizard` 启动时不会实时解析所有 `SKILL.md`，也不会自动写入 `skill.capability.json`。Capability metadata 是开发 / 发布阶段维护的机器可读补充，运行时只被 wizard、auditor 和 selftest 只读消费。

## 文件关系

- `SKILL.md`：人类和模型可读的能力说明。
- `references/`、`templates/`、`scripts/`、`README.md`：能力实现和辅助材料。
- `skill.capability.json`：机器可读 metadata，包含调度、路由、风险和验证字段。
- `metadata_sync`：记录确定性生成字段、人工字段、源文件 hash 和同步工具。
- `registry/wuyong-skill-capabilities.json`：派生索引，不是 source of truth。

`wuyong-skill-versions.md` 仍然是 repo-managed skill 的 name、path 和 version source of truth。

## 同步边界

`scripts/sync_skill_capabilities.py --write` 只更新确定性字段：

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
- `scheduling.habit_mode_requirement`
- `risk`
- `notes`
- `validation.trigger_eval_cases`

这些字段必须由维护者结合真实 skill 行为人工审核，尤其是 credentials、网络、git、commit/push、raw evidence、确认门和 trigger eval。

## 常用命令

检查全部 skill 是否同步：

```bash
python3 scripts/sync_skill_capabilities.py --check
```

只检查一个 skill：

```bash
python3 scripts/sync_skill_capabilities.py --skill wuyong-task-wizard --check
```

同步确定性字段：

```bash
python3 scripts/sync_skill_capabilities.py --write
```

同步单个 skill：

```bash
python3 scripts/sync_skill_capabilities.py --skill wuyong-task-wizard --write
```

同步后校验：

```bash
python3 scripts/validate_skill_capabilities.py --schema --sync
python3 scripts/build_skill_capability_registry.py
python3 scripts/build_skill_capability_registry.py --check
```

## Wizard 行为

Wizard 运行时只读消费已经生成的 `registry/wuyong-skill-capabilities.json`。如果 registry 缺失、过期或校验失败，wizard fallback 到：

- `wuyong-task-wizard/references/routing-matrix.md`
- `wuyong-task-wizard/SKILL.md`
- `prompt-packs/task-wizard.md`

Routing Decision Record 必须显示：

- `capability_metadata_used: true / false`
- `capability_registry_status: pass / stale / missing / invalid`
- `fallback_reason`
- `suggested_fix_commands`

## Drift 处理

当 `SKILL.md`、`references/`、`templates/`、`scripts/`、`README.md` 或相关 prompt pack 变化后，如果没有同步 metadata，`--check` 会报告 stale。处理顺序：

```bash
python3 scripts/sync_skill_capabilities.py --write
python3 scripts/validate_skill_capabilities.py --schema --sync
python3 scripts/build_skill_capability_registry.py
python3 scripts/build_skill_capability_registry.py --check
```

如果同步后发现 risk、trigger、notes 或 scheduling 不再真实，必须人工修改对应字段，再重新运行校验。
