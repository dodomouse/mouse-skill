# wuyong-novel-writer Novel Engine No-Vendor Adoption Audit

## Scope

- 本记录用于新增 `wuyong-novel-writer` 的外部参考 intake。
- 观察日期：2026-06-30。
- 观察方式：只读 public web / GitHub 页面观察。
- 本轮未 `git clone`，未下载源码树，未安装依赖，未运行第三方代码，未调用外部项目。
- 本轮只写入本文件：`upstream-audits/wuyong-novel-writer-novel-engine-adoption.md`。

## No-Vendor Statement

This audit is a no-vendor external reference record only. It does not copy third-party source code, templates, prompts, workflows, CLIs, metadata, installers, generated wrappers, screenshots, datasets, model files, or long passages from README / documentation.

`wuyong-novel-writer` 的本地 skill 内容必须是原创改写。外部项目只作为 no-vendor 参考，用于记录 source cards、通用 claim map、adoption / rejection decision、风险和本地原创设计启发。任何不可访问、无法核验或未观察内容必须标记为 `inaccessible`、`manual_paste_required` 或 `unverified`，不得补造细节。

## Source Cards

| source_id | URL | access_status | summary | adoptable_points | risks |
| --- | --- | --- | --- | --- | --- |
| novelforge | https://github.com/RhythmicWave/NovelForge | accessible/public_web_observed/no-vendor-summary-only | 面向 AI 长篇小说创作的引擎型工具，页面展示了卡片式创作、Schema 驱动、上下文注入、知识图谱一致性、审核结果卡片、工作流等方向。 | 可借鉴“结构化创作对象”“章节 / 角色 / 世界观可审查状态”“上下文一致性”“生成前后审核 gate”等通用思想。 | AGPL-3.0 项目；不得复制源码、规则、内置 workflow、prompt、元数据或 UI 结构。源码行为、依赖安全、运行质量均为 `unverified`。 |
| ai-novel-generator | https://github.com/YILING0013/AI_NovelGenerator | accessible/public_web_observed/no-vendor-summary-only | 面向多章节长篇小说生成的 LLM 应用，页面描述了设定工坊、章节生成、状态追踪、语义搜索、知识库、自动校对和可视化工作台。 | 可借鉴“长篇设定先行”“伏笔 / 角色轨迹追踪”“语义检索辅助长上下文”“自动校对矛盾检查”的通用需求分解。 | 需要 API key / 本地模型等外部运行条件；不得复制后端 / 前端 / launcher / prompt / workflow。实际功能完整性与 issue 状态仅页面级观察，标记 `unverified`。 |
| learnxinyminutes-docs | https://github.com/adambard/learnxinyminutes-docs | accessible/public_web_observed/no-vendor-summary-only | 编程语言速览文档项目，核心价值是用紧凑、可扫读、示例驱动的材料让读者快速进入主题。不是小说引擎。 | 仅借鉴“短小可验证示例”“渐进式概念暴露”“示例与解释相邻”的文档呈现思想，用于 `wuyong-novel-writer` 的教学 / 使用说明。 | 页面本身鼓励贡献者沿用格式，但本仓库 no-vendor 规则要求不得复制格式、文案、示例或文件结构。与小说创作无直接领域关系，领域采纳需 `adapt` 而非 `adopt`。 |
| inkos | https://github.com/Narcooo/inkos | accessible/public_web_observed/no-vendor-summary-only | 面向故事创作的 AI Agent 系统，页面展示长篇、短篇、剧本、同人、续写、开放世界互动、Studio / TUI / CLI、记忆、审稿、修订和状态共享等能力。 | 可借鉴“多形态故事任务路由”“重动作确认”“故事状态 / 记忆 / 审稿 / 修订分层”“创作结果来自真实工具状态而非对话承诺”的通用控制思想。 | 涉及 CLI / TUI / Studio / agent pipeline / 数据 API 推荐等实现与外部耦合；不得复制 skill、CLI、workflow、metadata、prompt 或项目结构。外部付费数据与 IP / 版权风险需默认拒绝或另行授权。 |
| blinkdl-ai-writer | https://github.com/BlinkDL/AI-Writer | accessible/public_web_observed/no-vendor-summary-only | 早期中文小说生成项目，使用 RWKV 系列模型方向，页面说明 GPU / CPU 运行、模型文件、网页界面和训练 / 续写限制，并声明旧信息仅供参考。 | 可借鉴“本地模型续写需要明确上下文窗口、硬件条件、采样限制和人工修订”的通用风险意识。 | 项目页面明确存在过时信息；涉及模型、训练数据、硬件、安装、脚本和示例文本。不得复制运行脚本、安装说明、模型配置、训练材料或生成样例。模型效果、数据来源合规性和依赖安全均为 `unverified`。 |

## Claim Map

| claim_id | generic_idea | sources | local_implication | status |
| --- | --- | --- | --- | --- |
| structured-story-assets | 长篇小说创作应把世界观、角色、地点、章节、伏笔、审稿结论等拆成可引用、可审查的结构化资产。 | novelforge, ai-novel-generator, inkos | `wuyong-novel-writer` 可设计原创 story bible / chapter plan / character state / continuity ledger 输出契约。 | adopt |
| schema-before-generation | 生成前先定义目标对象字段、约束和验收口径，比一次性长文本生成更可控。 | novelforge, ai-novel-generator | 本地 skill 可要求先产出 brief / schema-like checklist / acceptance matrix，再进入正文生成或改写。 | adopt |
| continuity-memory | 长篇一致性需要记忆、上下文检索、知识图谱或状态追踪，但这些只能作为辅助证据，不能替代人工判断。 | novelforge, ai-novel-generator, inkos | 本地 skill 可输出 context plan、continuity checks 和 contradiction review；不得声称真实检索已发生，除非有工具证据。 | adapt |
| review-and-rewrite-gates | 写作流程应包含草稿、审稿、修订、确认保存和风险提示，而不是直接宣称可发布。 | novelforge, inkos | 本地 skill 可提供原创 `draft -> review -> revise -> package` gate；完成态必须区分 `draft`、`reviewed`、`unverified`。 | adopt |
| multi-mode-story-routing | 小说、短篇、剧本、同人、续写、互动世界等任务需要不同 route 与约束。 | inkos | 本地 skill 可做轻量 task routing，但不复制外部 Studio / TUI / CLI action surface。 | adapt |
| compact-examples-docs | 使用说明可用短例子和紧贴解释帮助用户快速理解流程。 | learnxinyminutes-docs | 本地文档可原创编写最小示例和反例，不复制 learnxinyminutes 的格式、示例或贡献模板。 | adapt |
| human-ownership | 创作结果需要作者能够解释设定、风格、来源、修改点和风险。 | novelforge, ai-novel-generator, inkos, blinkdl-ai-writer | 本地 skill 应要求作者确认原创性、引用边界、IP 风险和人工修订责任。 | adopt |
| external-runtime-coupling | 外部项目的 GUI、CLI、workflow agent、API key、model runtime、installer 和 metadata 不属于本地 skill 必需能力。 | all | 本地 skill 默认不接入外部 runtime；如未来需要 adapter，必须单独授权、重新审计和 no-vendor 设计。 | reject |
| model-training-and-dataset | 小说生成模型、训练数据和网文素材可能带来版权、风格模仿、数据来源和内容安全风险。 | blinkdl-ai-writer, inkos | 本地 skill 应默认拒绝复制训练语料、仿写受保护作品、搬运第三方数据 API 输出或声称拥有数据授权。 | adopt |

## Adoption Matrix

| source_id | adopt | adapt | reject | defer | inaccessible | decision |
| --- | --- | --- | --- | --- | --- | --- |
| novelforge | 结构化创作资产、Schema 约束、上下文一致性、审核 gate 的通用思想。 | 改写为原创 story bible、chapter state、continuity ledger 和 verification gate。 | 源码、前后端结构、AGPL 派生实现、内置规则、prompt、workflow、模板、metadata、安装方式。 | 可视化编辑器、工作流 Agent、项目文件兼容。 | no | `adapt-no-vendor`：只采纳概念，不建立兼容实现。 |
| ai-novel-generator | 设定工坊、多章节连贯、状态追踪、语义搜索、知识库、自动校对的需求维度。 | 改写为原创 brief / outline / state / contradiction-check 输出契约。 | FastAPI / Next.js / launcher / API workflow / prompt / 配置文件 / 安装流程。 | 与外部向量库、模型 API、GUI 的真实集成。 | no | `adapt-no-vendor`：保留为长篇一致性需求参考。 |
| learnxinyminutes-docs | 示例驱动、紧凑教程、解释与例子相邻的文档思想。 | 用原创小说任务示例说明 skill 用法。 | 原项目格式、文件结构、示例文本、贡献模板、站点组织方式。 | 多语言文档矩阵和站点生成流程。 | no | `adapt-domain-docs-only`：只作文档表达参考。 |
| inkos | 任务路由、记忆 / 审稿 / 修订分层、重动作确认、状态来源于工具结果的思想。 | 改写为 skill 内部的轻量 route、review gate、human confirmation 和 evidence language。 | CLI / TUI / Studio、agent pipeline、skills 目录、workflow、metadata、prompt、安装器、数据 API 耦合。 | 开放世界互动、封面生成、多 agent runtime、外部数据源 adapter。 | no | `adapt-no-vendor`：只采纳控制面思想。 |
| blinkdl-ai-writer | 上下文窗口、采样限制、硬件 / 模型约束、人工修订必要性的风险意识。 | 写入本地风险提示：模型输出需审稿、续写需上下文预算、不能保证事实或质量。 | 运行脚本、模型文件、安装说明、训练配置、样例文本、网页界面、旧模型 runtime。 | 本地模型 adapter、训练数据治理、离线续写评测。 | no | `risk-reference-only`：作为风险参考，不作为实现来源。 |

## Inaccessible / Unverified Handling

- 本轮 5 个 URL 均能打开 public GitHub 页面，因此没有 `inaccessible` source card。
- 未读取完整源码树、未下载 raw 文件、未安装依赖、未运行项目；所有实现行为、依赖安全、运行质量、模型质量、issue 完整性均为 `unverified`。
- 如果后续页面不可访问或需要登录 / 权限 / 付费访问，必须标记 `inaccessible/manual_paste_required`，等待用户粘贴材料或重新授权观察；不得从记忆补造内容。
- 如果后续需要采用任何外部实现、兼容格式、模板、prompt、CLI、workflow、metadata、安装器或数据源，必须单独开新的 no-vendor audit 和授权 gate。

## Rejected / Blocked by Default

- 复制第三方源码、目录结构、README 长段原文、示例小说文本、prompt、workflow、模板、metadata、安装器、CLI、GUI、模型配置或训练脚本。
- 安装、克隆、下载模型、调用外部 API、接入第三方数据服务、运行外部项目。
- 声称外部项目的功能已在本地 skill 中实现，除非本仓库后续有原创实现和验证证据。
- 仿写受版权保护作品、搬运第三方语料、使用未授权角色 / IP / 世界观素材作为默认输入。
- 把外部项目 license 视为本地可复制授权；本记录只支持 no-vendor concept intake。

## Local Original Design Implications

- `wuyong-novel-writer` 可围绕原创 brief、story bible、chapter outline、continuity ledger、draft、review report、revision plan 和 publish-risk note 组织输出。
- 长篇任务应默认区分 `planning`、`drafting`、`reviewing`、`revision`、`packaging` 阶段，并显式标注哪些内容是 `unverified`。
- 风格控制应使用用户提供的原创风格目标和抽象约束，不复制外部风格模板或受保护作品表达。
- 对外部事实、历史、科学、法律、医疗、金融等内容，小说 skill 也应要求来源边界和事实核验状态。
- 对交互小说 / 开放世界 / 多 agent 写作等方向，仅保留未来 proposal；默认不引入外部 runtime 或自动化执行面。

## Risk Summary

- 版权与 no-vendor 风险：小说生成项目常包含示例文本、prompt、workflow、模型和数据来源；本地只允许原创改写和概念级参考。
- 许可风险：部分项目使用强 copyleft 或包含独立 license；本记录不产生复制、派生或兼容承诺。
- 运行风险：未运行第三方项目，所有功能、依赖、模型效果、issue 状态和安全性均为 `unverified`。
- 外部耦合风险：GUI、CLI、agent pipeline、API key、模型 runtime、数据 API、安装脚本都不得默认进入 `wuyong-novel-writer`。
- 内容安全风险：长篇创作可能触及仿写、未授权 IP、训练语料、敏感内容和事实误导；本地 skill 应把人工审稿、来源边界和原创性确认作为 gate。
