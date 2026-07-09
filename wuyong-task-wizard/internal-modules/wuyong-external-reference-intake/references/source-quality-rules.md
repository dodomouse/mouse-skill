# Source Quality Rules

外部来源 intake 只记录可审查摘要和 adoption decision，不把来源正文变成本仓知识。

## 质量维度

| 维度 | 判断问题 |
| --- | --- |
| access_status | 是否有 direct text、PDF text、manual paste、partial 或 inaccessible |
| primary_source_status | 是否为作者、官方文档、论文、项目 README、二手转载、营销稿或未知 |
| freshness | 发布时间和 retrieved_at 是否足够支持当前判断 |
| bias_or_interest | 作者、组织、商业推广、榜单或工具推荐是否有明显利益相关 |
| evidence_density | claim 是否有事实、示例、数据、链接或只是观点 |
| verification_need | claim 是否需要联网、官方文档、代码、测试或人工确认 |

## Trust Level

- `high`：官方文档、项目 README、论文或作者一手说明，且来源可访问。
- `medium`：文章、报告或经验总结，claim 能和本地需求对应，但仍需验证。
- `low`：营销稿、榜单、二手摘录、无日期或证据稀薄内容。
- `unknown`：不可访问、只有标题、只有 URL、来源身份不明或用户只给出不完整摘要。

## 事实与观点分离

- 事实 claim：需要证据摘要、来源位置和是否需二次验证。
- 观点 claim：可以作为 adoption candidate，但不能写成 verified knowledge。
- 推荐 claim：必须说明适用前提、风险和本地替代方案。
- 工具清单 claim：不能自动触发安装；只可进入 external-install-only 或 defer。

## 不可访问来源

不可访问来源必须写清：

- `access_status: inaccessible` 或 `manual_paste_required`
- `confidence: low / unknown`
- `requires_external_verification: true`
- 不得补造作者、发布日期、license、正文内容或结论。
