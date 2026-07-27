# Project Profile Rules

项目画像只保存可追溯的当前投影，不把目录命名或常见技术栈猜测写成确定事实。

- 项目名可由根目录名确定；
- Git revision 来自实际 `git rev-parse HEAD`，不可用时为空并标记 `unknown`；
- 语言由授权文件扩展名形成 `possible` 候选；
- framework 只在 package/build 配置中出现明确 dependency / plugin 时记录；
- layers、modules、critical flows、contracts、external systems 与 devices 没有直接证据时为空；
- 目录、import、文件名、README 宣传、TODO、mock 和 fixture 都不能升级为已实现能力；
- 每个候选记录 evidence path 和 `possible|unverified|review_required`；
- 项目根在持久文件中使用 `.`，避免写入机器特定绝对路径。

`project.agent-profile.json` 是项目级约束入口，不是 Scope Lock 或完成证据。

## 统一术语权威角色

`domainLanguage` 只保存既有统一术语文件（包括 `domain-glossary.md`）、明确的
`CONTEXT.md`、领域说明/领域模型等
领域语言资料，或 Business Map 配置/索引的项目相对引用：

- 有效 Business Map 存在时使用 `role: projection`、
  `authoritySource: business_map`，不得复制 claim、term、ontology；
- 用户长期维护的 glossary/terminology、`CONTEXT.md` 或领域说明类文件使用
  `role: authoritative_input`、
  `authoritySource: user_maintained_domain_doc`，引用仍保留来源置信度；
- 静态扫描候选只能使用 `role: proposal` 或保持
  `unverified/review_required`；
- `projection` 与 `authoritative_input` 互斥，新画像不输出冲突的 legacy 字段；
- 没有来源时 `references: []`，不得创建空 glossary 或 `CONTEXT.md`。

## 重要决策投影

`decisionRecords.status` 使用 `not_found|referenced|review_required`，只表达现有来源的
投影状态，不升级为 `verified`。`decisionRecords` 只索引已存在的 Markdown 决策记录。有效记录必须有标题以及非空
Context、Decision、Consequences；不完整文件只进入 `reviewRequiredCandidates`，模块不修改
或补齐它。

建议创建 Decision Record 的规则是三条件 `all`：

1. `durable_impact`：选择具有持久或跨边界影响；
2. `real_alternatives_and_tradeoffs`：当时确实存在多个真实方案并且需要记录实际取舍；
3. `future_rationale_value`：理由对未来维护、回滚或重新选择有持续价值。

任一条件不满足时不创建记录，更不得创建空 `ADR.md` 或 `docs/DECISIONS.md`。

`knowledge.domainLanguage`、`knowledge.decisionRecords` 在 schema `1.0` 中保持可选。
旧画像缺少字段或仍使用 `projectionOnly/sourceOfTruth` 时可读；刷新后迁移为
`role/authoritySource`。
