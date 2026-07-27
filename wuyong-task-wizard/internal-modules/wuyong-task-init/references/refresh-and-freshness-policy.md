# Refresh and Freshness Policy

manifest 至少绑定：

- 当前 Git revision 与每个子仓库 revision；
- 项目画像生成时间；
- code-map 源 revision；
- business source 更新时间/摘要；
- command catalog 与 verification profile 来源摘要；
- `AGENTS.md` 受管理区域版本；
- task-init module version；
- build/package、CI、模块目录、API/Schema 和测试结构的摘要。
- `knowledge.domainLanguage` / `knowledge.decisionRecords` 的来源摘要与画像投影摘要。

状态：

| 状态 | 判定 |
| --- | --- |
| `fresh` | revision 与关键来源摘要均未变化 |
| `partially_stale` | revision 或普通文档变化，但关键来源未变化 |
| `stale` | build/CI/module/API/Schema/test 或地图/知识来源变化 |
| `unknown` | 无 manifest、来源不可读或缺少可比较证据 |

stale 不自动阻止普通任务，但高风险修改必须提醒使用当前源码复核。`validate --strict` 在
stale/unknown 时不能返回完整 pass。`refresh` 只更新发生变化或显式选择的目标；无变化时
返回 `unchanged|already_current`，不改时间戳。

`freshness.inputs.profileProjection` 绑定统一术语来源、Decision Record 来源和画像投影。
仅刷新 `freshness-record` 时必须保留旧投影基线，不能把当前来源摘要写回并洗白陈旧画像；
需要同时刷新 `project-profile` 和 `freshness-record` 才能接受新的投影来源。
