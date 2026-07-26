# Release Notes V8.3

> 历史说明：本文件记录 V8.3 当时行为，已由 [RELEASE_NOTES_V9.0.md](./RELEASE_NOTES_V9.0.md) 取代。当前执行、测试、运行时与验收合同以 V9.0 和活跃 `SKILL.md` 为准。

## 状态

V8.3 面向 GPT-5.6 收口活跃 skill 指令：减少重复编排与历史叙事，把确定性规则留给脚本/reference，把任务生命周期、profile authority 和完成权限收敛到单一责任点。

## 公开调用面

只有一个公开任务入口和三个显式 modifier：

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

direct modifier call 继续兼容解析，但统一规范化到 wizard combined call；modifier 不创建独立 lifecycle。

## 核心变更

- `wuyong-task-wizard` 瘦身为 facade：Instruction Analysis、Slice/Path/Policy、Resume/Recovery、workflow admission、delegation handoff 与 Verification Gate。
- 所有 executable wizard route 强制经过 `wuyong-workflow-runtime` admission/control；`control-only` 不生成 runtime artifact，复杂 route 才进入 `contract-required|full-runtime`。
- canonical `wuyong-habit` 成为唯一 profile authority；workflow 只能提交 requested profile。
- `wuyong-habit-ultra` 保持公开可发现，declared/concurrent/refill target 固定表达为 8，effective range 为 0..8；低于 8、no-spawn 或 refill 失败必须有 Downshift Record。
- `wuyong-loop-task` 保留 direct call，经兼容归一化成为 bounded-loop modifier；只消费 runtime primitives，不自建 runner。
- `wuyong-optimize-test` 保留固定 `<IMPLEMENTATION_ROOT>/test`。原生 runner 位置必须是 `confirmed_native_location`；`detected-only` 不能 pass。
- `wuyong-check-version` 移除 habit 依赖，使用 Git ancestry 精确区分 `equal|ahead|behind|diverged`，不自动升级。
- `wuyong-code-map` 保留 deterministic impact query、evidence provenance、置信度与候选/已验证边界。
- `wuyong-business-map` 保留 source registry、claim-source、ontology、graph、验证缺口与 No-vendor 治理。
- 九个高频活跃 instruction 不再内嵌逐版本历史；历史与架构叙事迁回 README、cluster 与本 release note。

## 版本

| 能力 | 版本 |
| --- | --- |
| wuyong-task-wizard | 2.29 |
| wuyong-workflow-runtime | 1.3 |
| internal wuyong-habit | 1.3 |
| wuyong-habit-ultra | 0.7 |
| wuyong-loop-task | 0.2 |
| wuyong-optimize-test | 0.2 |
| wuyong-check-version | 0.2 |
| wuyong-code-map | 0.9 |
| wuyong-business-map | 0.4 |

## 兼容与迁移

- 旧数字菜单不恢复；healthcheck、bugfix、code-analysis、small-task、large-playdown、takeover 是内部 route templates。
- workflow/Ultra/Loop 的 capability normalization target 保持稳定。
- lite/full 继续作为内部 compatibility modules；Ultra 保持根级 discoverable modifier。
- check-version 保留 legacy `status`、`remote_head` 与 `updates_available`，同时新增精确 relation 与 ahead/behind counts。
- 第三方 skill 不 vendor；所有写入、publish 和 knowledge promotion 仍受原 gate 约束。

## 验证合同

V8.3 新增 `scripts/run_skill_slimming_selftest.py`，检查：

- 唯一 public entry、三个 modifier 与 normalization；
- 九个 active instruction 的行数预算、authority 与历史叙事迁移；
- wizard/workflow/habit/Ultra/Loop/Test/version/map 核心标记；
- prompt 七字段、reference authority、旧菜单与默认 Ultra 禁止项；
- 版本注册和 quick/full 检查接线。

发布完成声明必须以实际运行的 selftest、skill/capability/version registry 校验、相关领域测试、quick/full checks 与 Verification Gate 为准；未运行或失败项保持 unverified/blocked，不得写 pass。
