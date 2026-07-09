---
name: wuyong-external-reference-intake
description: 当用户需要把外部文章、PDF、网页、GitHub README、论文、报告或第三方 skill / 工具介绍整理成 no-vendor 的 Source Card、Claim Map 和 Adoption Matrix，并判断是否吸收到 aiskill 或当前项目时使用；不用于复制全文、vendor 源码、自动安装外部工具或把营销稿当事实。
---

# wuyong-external-reference-intake

`wuyong-external-reference-intake` 是 internal support skill。它把外部参考材料整理成可审计的 adoption decision，而不是把外部文章、模板、源码或第三方 skill 搬进仓库。公开入口仍然只有 `wuyong-task-wizard`，用户不需要记忆或直接选择本 skill。

## 优先入口

- Source quality rules：`references/source-quality-rules.md`
- Adoption decision rules：`references/adoption-decision-rules.md`
- No-vendor policy：`references/no-vendor-policy.md`
- 输出三件套模板：`templates/source-card-template.md`、`templates/claim-map-template.md`、`templates/adoption-matrix-template.md`
- 最小骨架脚本：`scripts/intake_external_reference.py`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 触发与排除

触发场景：

- external article review
- PDF / webpage / GitHub README / report intake
- source validation
- claim map
- capability mapping
- adopt / reject / defer 决策
- no-vendor decision
- 用户要求把外部项目、文章思想或第三方 skill 经验吸收到 `aiskill` 或当前项目

不触发：

- 普通网页摘要，且没有本地采纳、审计或治理目标
- 复制外部文章全文、长段翻译或长段改写
- vendor 第三方源码、模板、安装器、prompt pack、wrapper 或二进制资源
- 自动安装外部工具、全局配置 hook 或联网拉取依赖
- 未验证就写 `KNOWLEDGE_ROOT`
- 把营销稿、榜单或个人观点当作已验证事实
- 新增 task-wizard 第 7 个菜单项或要求用户记忆内部 skill 名称

## 输入边界

最小输入：

- 来源位置：URL、本地路径、用户粘贴摘要、GitHub README 路径、论文或报告引用
- 目标用途：用于 `aiskill`、当前项目、某个 skill、某个 verification / governance gate，或仅作为 audit 记录
- 访问状态：direct text、PDF text、inaccessible、manual paste、partial
- 写入授权和 allowed files；没有授权时只输出 proposal，不写文件

边界：

- 未经授权不得联网读取来源。
- 本地 PDF、截图、全文、trace 和 raw JSON 属于 raw evidence，不写入 Markdown-only context。
- 对不可访问网页或只有 URL 的来源，必须标记 `manual_paste_required`、`partial` 或 `inaccessible`，不能补造内容。
- 版权和 license 不能臆造；未知就写 `unknown`。

## 标准流程

1. 建立 Source Card：记录 source id、title、type、author/org、日期、访问状态、trust、freshness、bias、no-vendor decision。
2. 建立 Claim Map：把来源中的事实、观点、建议、工具清单、流程模式、风险提示拆成可审查 claim。
3. 建立 Adoption Matrix：逐条映射到现有 `wuyong-*` 能力，决策为 already-covered、extend-existing-skill、create-new-wuyong-skill、add-template-only、add-reference-only、external-install-only、reject 或 defer。
4. 执行 no-vendor 检查：确认没有复制全文、第三方源码、长模板、安装包装器、hook 或外部项目目录。
5. 路由产物：raw evidence 去 `ARTIFACT_ROOT` 或用户授权位置；Markdown 只保留摘要、claim map、adoption matrix、no-vendor decision 和链接。
6. 如要落地为本仓修改，必须通过 Policy Decision、allowed paths、Verification Gate 和 Change Impact Review。

## 停止条件

- 来源不可访问且没有用户提供可审查摘要。
- 用户要求复制全文、vendor 源码、绕过 license 或直接安装外部工具。
- 来源涉及 credentials、cookies、private repo、隐私或未授权网络访问。
- 目标写入路径不在 allowed files 内。
- 需要把未验证观点提升到 `KNOWLEDGE_ROOT` verified knowledge。

## 按需读取

- `references/source-quality-rules.md`：需要判断来源质量、primary source、bias、freshness 或 confidence 时读取。
- `references/adoption-decision-rules.md`：需要决定 adopt / reject / defer 或映射到现有 skill 时读取。
- `references/no-vendor-policy.md`：遇到文章全文、PDF、第三方源码、GitHub repo、外部 skill 或 license 风险时读取。
- `templates/*.md`：生成 Source Card、Claim Map、Adoption Matrix 时使用。
- `scripts/intake_external_reference.py`：需要从 Markdown / text fixture 生成三件套骨架时使用；无网络、无外部依赖。

## 交付与验证

交付必须包含：

- Source Card
- Claim Map
- Adoption Matrix
- No-Vendor Decision
- Knowledge / Skill Update Proposal，若有本地落地候选
- 未验证、partial、blocked 或 deferred 的剩余缺口

最低自检：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-external-reference-intake/scripts/self-test.sh
```

通过标准：

- 模板字段齐全。
- fixture 可生成三件套骨架。
- vendor violation fixture 被阻断为 `blocked-no-vendor`。
- 不访问网络，不解析真实 PDF，不写外部目录。

## 反合理化规则

| 常见跳步理由 | 必须遵守的现实约束 |
| --- | --- |
| “文章观点很好，直接沉淀成知识” | 未验证只能写 adoption candidate 或 proposal，不能写 verified knowledge |
| “只是模板，复制一点没关系” | 外部模板、源码、prompt 和长段正文都不进本仓；本地实现必须原创改写 |
| “先装工具试试” | 本 skill 不负责安装外部工具；安装需要单独授权和风险说明 |
| “网页打不开也能凭印象写” | 不可访问来源只能写 inaccessible / manual_paste_required / unverified |

## 验证证据

算 evidence：

- 用户提供的来源 metadata 或短摘要
- 可访问来源的短证据摘要和链接
- Source Card、Claim Map、Adoption Matrix
- no-vendor 检查结果
- 自检命令输出

不算 evidence：

- 未访问来源的推测
- 文章全文、长段翻译、第三方源码或未授权截图
- 角色扮演 checklist
- 未运行的测试计划
