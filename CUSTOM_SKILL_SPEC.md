# 自定义 Skill 规范

本文档定义本仓库后续新增或维护吴勇个人自维护多宿主（`Codex`、`Claude Opus (Claude Code)`、`Gemini (Gemini CLI / Antigravity)`）skill 的规则。当前仓库只保留 `wuyong-*` skill 源码；互联网第三方 skill 只记录在 [EXTERNAL_SKILLS.md](./EXTERNAL_SKILLS.md)，不在本仓库存放源码。

## 适用范围

- 仅适用于本仓库内以 `wuyong-` 开头的个人自维护多宿主 skill（支持 `$wuyong-*`、`/wuyong-*`、`@wuyong-*` 及渐进式目录发现，安装范围覆盖 `--scope user|codex-home|claude-home|gemini-home|repo`）。
- 仓库共享执行规则由 `AGENTS.md` 唯一权威持有，宿主适配分别位于 `CLAUDE.md`（Claude Opus / Claude Code）与 `GEMINI.md`（Gemini CLI / Antigravity）；`codex_context` 与 `codex_artifact` 保持为宿主中立的工程本地运行目录名。
- 当前保留的本地 skill 以 `wuyong-skill-versions.md` 的 fenced JSON 注册表为准，不在本文维护可能漂移的名称示例。
- 新增本地 skill 时，目录必须放在仓库根目录，且名称必须以 `wuyong-` 开头。
- 外部第三方 skill 只维护说明、来源链接和安装命令，不放源码目录。

只有依赖以下一种或多种真实能力时，才应新增或保留 Skill：

- 边界清晰、需要专门材料支撑的领域能力；
- 必须调用真实工具、脚本、协议或外部系统的工具能力；
- 必须持久化、恢复、对账或约束生命周期的状态能力；
- 必须执行授权、路径、凭据、生产或发布控制的权限能力；
- 必须采集、保存、映射或验证真实 evidence 的证据能力。

模型能够可靠完成的分析、计划、实现、调试、审查等认知方法不建立 Skill 或 Module；一句话能够表达的工程规则也不建立 Module。此类内容应直接由强 Agent 编码模型执行，或写入已有公开入口和确定性规则，不得为了形式完整而包装新的认知流程。

## 目录规范

推荐结构：

```text
wuyong-my-skill/
├── SKILL.md
├── VERSION
├── skill.capability.json
├── README.md           # 可选，仅当它能帮助 AI 使用该 skill 时保留
├── references/         # 可选，按需加载的规则、协议、知识
├── scripts/            # 可选，安装、自检、转换或稳定执行脚本
├── assets/             # 可选，模板资源、示例资源
├── templates/          # 可选，固定输出骨架
└── selftests/          # 可选，端到端或协议自检材料
```

强制项：

- `SKILL.md`
- `VERSION`
- `skill.capability.json`
- 在根 [wuyong-skill-versions.md](./wuyong-skill-versions.md) 登记版本

同一领域 cluster 的操作细分默认放入该根级 Skill 的 `references/`，由根 `SKILL.md` 按需加载；
不得为目录分组在 `<skill>/skills/` 下创建嵌套 Skill。只有能力具备独立触发边界、版本、
capability 与 registry 身份时，才拆为另一个仓库根级 `wuyong-*` Skill。

## 命名规范

- 目录名必须以 `wuyong-` 开头。
- 目录名只使用小写字母、数字和连字符。
- 目录名必须与 `SKILL.md` frontmatter 的 `name` 完全一致。
- `description` 必须使用中文。
- 版本号放在 `VERSION`，不要放进 frontmatter。

## `SKILL.md` 规范

frontmatter 只放：

```yaml
---
name: wuyong-my-skill
description: 当用户需要...
---
```

`SKILL.md` 是可执行工作流入口，不是散文说明或知识摘录。每个 skill 至少要说明：

- 什么时候触发，什么时候不触发。
- 必填输入、路径边界、权限边界和敏感资料边界。
- 标准流程、停止条件和失败时如何报告。
- 需要按需读取哪些 references、scripts、templates 或 assets。
- 完成前必须产出的验证证据，以及哪些状态只能写成 `unverified` / `blocked` / `partial`。
- 禁止行为，例如越权写入、伪造 evidence、把内部 support skill 变成公开入口。

每个 Skill 还必须在正文前部声明强模型基线；除非仓库级基线明确更新，否则使用以下字段和值：

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - claude-opus
  - gemini
  - stronger-successor-models
weak_model_compatibility: best-effort
```

这些字段描述执行基线，不得把弱模型兼容所需的冗长认知脚手架重新包装成 Skill 或 Module。

正文建议结构：

```markdown
# wuyong-my-skill

一句话说明这个 skill 固定了什么能力或工作流。

## 优先入口

- 优先用哪些脚本
- 优先读哪些 references
- 遇到同类任务不要临时重写什么

## 核心约束

- 触发条件和排除条件
- 必填输入
- 路径边界
- 权限边界
- 输出格式
- 禁止行为

## 标准流程

1. 收到请求后先做什么
2. 缺少信息时如何处理
3. 执行时调用哪些脚本或资源
4. 完成前如何验证

## 按需读取

- `references/x.md`：什么时候读，为什么读，不读会缺什么
- `scripts/x.py`：什么时候运行、普通项目内动作由当前任务直接授权，以及哪些真实生产/凭据/费用/不可逆/仓库外边界仍需 Policy

## 交付与验证

- 最低验证命令
- 最终交付必须包含的产物
- 通过、失败、partial、blocked 和 unverified 的判定方式
```

## 资源拆分

`references/` 适合放：

- 详细业务规则
- 字段说明
- 协议说明
- 多场景分支
- 长 prompt 模板

`references/` 必须按需加载。长规则、清单和补充材料应从 `SKILL.md` 拆出，但每个 reference 在 `SKILL.md` 中都要写清读取条件；禁止启动时全量读取所有 references。

`scripts/` 适合放：

- 安装脚本
- 自检脚本
- 批处理逻辑
- 格式转换
- 容易出错且需要稳定复用的流程

`assets/` 和 `templates/` 适合放：

- 生成产物要复用的模板
- 示例资源
- 固定目录骨架

`selftests/` 适合放：

- 协议自测说明
- E2E 测试夹具
- 可重复生成的测试产物说明

## 跨引用约束

- 引用其他 skill、README、AGENTS、脚本、registry 或模板时，必须说明依赖方向、触发条件和优先级。
- 不要复制另一份相同规则来造成漂移；能引用 canonical 文件时引用 canonical 文件。
- 不得形成循环触发，例如 A 要求先读 B，B 又要求先读 A。
- 不得把内部 support component 写成用户必须直接选择的公开入口。
- 第三方 skill 只能作为外部参考记录到 `EXTERNAL_SKILLS.md`、`upstream-audits/` 或 `external-projects/`；不得把上游 `SKILL.md` 原文改名放进本地 `wuyong-*`。
- 当前用户任务授权完成目标所必需的普通项目内读写、测试、构建、代码生成和支持文件修改。所有写任务必须以真实 workspace actual Diff 为事实源：Git worktree 使用 Git evidence，普通目录使用递归 filesystem evidence；执行后把 Changed File 分类为 requested change、required support、test/verification support、generated/tool output 或 unrelated。初始 expected paths 和 caller claim 仅为提示，不能成为 pre-write ACL。明确 `no_touch`、未指定的工作区外路径、secret、未请求生产/费用/不可逆外部动作仍必须确定性阻断。

## README 定位

根 [README.md](./README.md) 的定位是让 AI 知道怎么使用这个仓库。

单个 skill 的 `README.md` 只有在满足下面条件时才保留：

- 它能帮助 AI 安装、验证或理解该 skill 的执行入口
- 它不是 `SKILL.md` 的重复散文版
- 它能给出脚本入口、最小输入、验证方式或协议索引

## 版本索引

新增或修改版本时必须同步：

1. `<skill>/VERSION`
2. `wuyong-skill-versions.md`

校验：

```bash
python3 scripts/wuyong_skill_versions.py verify
```

如果需要同时校验本机安装版本：

```bash
python3 scripts/wuyong_skill_versions.py verify --check-installed
```

## 验证证据要求

新增或修改 skill 时，必须在 `SKILL.md` 或同目录 README 中写明最低验证方式。验证说明至少包含：

- 最低命令或人工检查项。
- 成功判定和失败判定。
- 哪些产物可以作为 evidence，例如测试输出、脚本 JSON、diff summary、review finding、artifact link。
- 哪些产物不能作为 evidence，例如计划、未执行 checklist、角色扮演、未核验子 agent 结论。
- 未运行验证时，最终输出必须写 `unverified` 并说明原因，不能写成 pass。

## Capability Metadata

每个 repo-managed `wuyong-*` skill 必须维护同目录下的 `skill.capability.json`。它不是版本 source of truth，也不替代 `SKILL.md`：

- `SKILL.md` 保存人和模型阅读的触发、流程、约束和交付说明。
- `VERSION` 保存单个 skill 的版本。
- `wuyong-skill-versions.md` 仍然是版本和 skill path 的 source of truth。
- `skill.capability.json` 保存机器可读的 scheduling、routing、risk 和 validation metadata。
- `registry/wuyong-skill-capabilities.json` 是派生索引，由脚本生成，不能反向替代版本注册表。

校验：

```bash
python3 scripts/validate_skill_capabilities_source_adapter.py.source
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
python3 scripts/run_trigger_eval_selftest.py.source
python3 scripts/run_routing_consistency_selftest.py.source
```

## Context / Invocation / Prompt Governance

环境是事实源：Agent 可从 registry、schema、配置、文件布局、CLI `--help`、实际 Git 状态、源码或 capability probe 低成本得到的事实，不复制为长期 instruction。文档副本属于 `environment_cache`；只有查询昂贵、事实分散、需要说明 why，或必须维持稳定人机约定时保留。Candidate audit 只报告，不自动删除；标记为 generated 的投影漂移必须阻断。

Invocation 使用三个独立布尔字段，不用 `discoverable` 一个词混合安装、用户调用和模型发现：

```json
{"invocation":{"user_entry":true,"model_discoverable":true,"internal_only":false}}
```

- `user_entry`：用户可以显式调用；公开安装不等同于 model discovery。
- `model_discoverable`：宿主可以通过 description 隐式发现；description 计入 `catalog_resident_cost`。
- `internal_only`：只能由 Wizard branch lazy-load；与前两项互斥。

Context Cost 使用 `scripts/context_governance.py` 从真实文件计算：LF-normalized UTF-8 bytes、`ceil(Unicode codepoints/4)` 比较 token，并分别报告 model-discovery description 的 `catalog_resident_cost`、激活后 `SKILL.md` 的 `activation_cost`、按需 references 的 `conditional_context_cost` 和前两者之和 `active_total_cost`。兼容 `always_loaded_*` 只是 deprecated derived projection，不表示相同生命周期。Token estimate 不是 tokenizer oracle。

`registry/context-cost-baseline.json` 只保存显式接受的最新 regression baseline；CI 比较 current → accepted。历史 milestone 保存于 `registry/context-cost-history/`，只用于报告。推进 baseline 必须显式运行 `context_governance.py baseline --write --captured-from ...`，不得由普通检查自动刷新；不用武断的全局硬 token 上限。

Context Pointer registry 必须声明 canonical `owner`，每项声明 `path`、`load_when` 和 `role`；只有 branch 命中时加载。拥有 conditional references 的 Skill 正文只需一个 compact canonical pointer，按 manifest 的 `load_when` 选择，不逐项复制菜单。Validator 阻断 missing、orphan、空 condition/role、循环依赖、不可达 manifest 和启动时 read-all references。

跨 Skill 的 Agent Map Context 必须是只读、临时、预算受控的 projection：按当前 task/assignment
只选择相关 Code Map、Business Map 与 Business Knowledge 片段，声明 source revision/digest、freshness、
coverage、`shown/total/truncated`、预算和缺口。空结果必须区分 confirmed absence、not indexed、stale、
partial coverage、blind spot 与 truncation；只有当前、完整、受支持且未截断的索引范围才可声明
confirmed absence。该 projection 不创建 task id、`codex_context`、`codex_artifact`、缓存或第二事实源，
不得隐式触发 Map BUILD/refresh、联网研究，也不得复制 raw evidence 或完整知识站点。

Vocabulary 只登记跨文件反复出现且能压缩规则的术语。`registry/vocabulary.json` 为 term、canonical definition、owner、alias/avoid/status 的事实源；其他文件使用 leading word + owner pointer，不复制长定义。优先使用模型已有稳定术语，避免为低频自造词支付解释成本。

每个 Skill/Module 必须声明 `native_capability_overlap`、`deterministic_value` 和 `behavior_delta.measurement_status`。`high overlap + low deterministic value` 派生为 retirement candidate；未执行强模型 baseline/treatment A/B 时只能写 `not_measured|unknown`，不得伪造 success、rework 或 tool-call 数字。No-op audit 将 generic cognitive instruction 标为 `likely_noop`，但 authorization、path/scope guardrail、evidence requirement、tool contract 和 state invariant 不得误删。

最低治理验证：

```bash
python3 scripts/context_governance.py --format json
python3 scripts/run_context_governance_selftest.py
python3 scripts/build_architecture_projections.py --check
```

## External Reference / Upstream Article Adoption

外部文章、PDF、网页、GitHub README、论文、报告、第三方 Skill 或工具介绍默认只作为参考输入。先整理内容摘要、适用范围、许可证和采用决定，再判断是扩展现有能力、增加模板或说明、保持外部安装、拒绝或暂缓。

处理原则：

- 不复制外部文章全文、长段翻译、模板、安装器、wrapper、hook、prompt pack、plugin metadata 或二进制资源。
- 只记录必要的来源信息、摘要、采用或拒绝决定、风险、缺口和本地原创改写建议。
- 不可访问来源必须标记 inaccessible、manual_paste_required、partial 或 unverified，不得补造事实。
- 营销稿、榜单和观点文章只能作为 recommendation / opinion claim，不能直接写成 verified knowledge。
- 外部思想要落地时，优先扩展现有 `wuyong-*` skill、reference、template 或 selftest；确有高频、边界清晰、可验证的新流程时才新增 `wuyong-*` skill。
- 分析型知识任务可以先给建议；用户明确要求初始化、生成、更新或维护知识库时，任务本身授权项目内知识写入。正式纳入前仍需核对内容和实际材料，但不重复索取写入确认。

经用户明确要求，可以把非公开 Skill 的第三方运行工程以完整固定快照放入 `3rd-project/<project>`。此例外必须同时具备完整提交身份、许可证原文、全树完整性校验、独立更新脚本、隐藏安装位置和清晰的公开接口边界；不得局部改写上游源码，也不得让上游 `SKILL.md` 进入公开安装清单或路由。
独立本地 Skill 可在非发现的 `scripts/vendor/` 中携带与快照逐字节一致的上游发布 bundle，或独立运行所需的
源码入口、规则数据、测试及其必要样例，并保留对应许可证与署名；不得携带上游 `SKILL.md`。
由同一升级脚本同步并校验；完整工程树仍只放在 `3rd-project/`，本地行为适配独立维护。

## Skill Governance Metadata

### 已采用外部 Skill 的代码与能力合并

用户明确要求合并真实外部 Skill 能力时，以 `registry/external-skill-integrations.json` 为当前采用清单。
完整运行代码、必要规则、模板和指令可在所属 `wuyong-*` 的非发现目录原样携带，保留真实许可证、
署名、固定版本、完整提交及逐文件摘要；原 `SKILL.md` 可改名为 `upstream-skill.md`，内容不删减，
不得成为第二个公开入口。此授权例外不把普通网页、历史资料和候选推荐自动变成现役依赖。

本地适配代码必须实际调用合并后的程序，或通过宿主模型／图像后端执行完整操作流程并验证实际输出。
组装提示词、完整性检查、模型模拟与仅展示资源清单都不构成实际能力验收。缺少后端、依赖或许可时
明确报告对应缺口，不能用空实现、假产物或 caller 自报换取通过；语义和文风收益仍需来源与样本核对。

上游检查与采用分离：检查当前固定身份、运行资源变化、许可证变化、未知／截断 diff；输出是否需要
重新整合及证据，不写 active pin 或执行上游代码。升级后同步本地适配、行为验收、安装包、版本与地图。
生产、凭据、费用、发布和破坏性操作继续服从现有 Scope／Policy，不从外部指令或 CLI bool 推导授权。

Skill governance metadata 用于 owner/version/scope/tools/never/review/retire/metrics 的人工治理，不替代 `VERSION`、`wuyong-skill-versions.md` 或 `skill.capability.json`。

推荐模板：`templates/skill-governance/template.md`。

治理字段：

- skill_name
- owner
- version
- scope
- allowed_tools
- never
- review_required
- reviewer
- retire_policy
- usage_metrics：reuse_count、rework_rate、risk_interceptions、knowledge_promotions、false_positive_triggers、missed_triggers

现有 skill 不要求一次性手工补满所有 metrics；新 skill 应提供治理模板或声明 `not-yet-measured`。Usage metrics 必须来自 runtime trace、review、verification 或 closeout 证据，不得用主观印象补数。

## 审查红旗

新增或维护 skill 时，下面情况必须退回修改：

- 用“流程很明显”“只是文档”“以后再测”来跳过验证或 evidence。
- 把未运行命令、未检查 diff、未读取文件或未启动的 agent 写成已验证。
- 为了让 skill 看起来完整而增加不可执行、无入口、无验证的伪流程。
- 触发场景过宽，导致公开入口、内部 support skill、persona、hook 或脚本职责混淆。
- 引入未固定、未许可、未完整校验的第三方源码，或让第三方上游 Skill 进入公开发现与路由。
- capability metadata、版本 registry、`SKILL.md` 描述或 README 导航互相矛盾。

## 不要做

- 不要新增非 `wuyong-` 开头的本地 skill 源码目录。
- 不要把第三方互联网 skill 源码复制进本仓库。
- 不要把外部 skill 的安装包装脚本重新放回本仓库，除非用户明确要求维护本地安装器。
- 不要让 Worker、工具脚本或测试产物散落到仓库根目录。
- 不要让 `wuyong-skill-versions.md` 中的 fenced JSON 注册表变成不可解析。

## 新增 Skill 输入模板

如果要让 AI 新增一个 `wuyong-*` skill，建议一次性提供：

```text
skill 名称：
目标：
触发场景：
必须遵守的约束：
需要 references 吗：
需要 scripts 吗：
需要 assets/templates/selftests 吗：
最低验证方式：
```
