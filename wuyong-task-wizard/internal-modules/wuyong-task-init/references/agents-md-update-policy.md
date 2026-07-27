# AGENTS.md Update Policy

只维护以下成对标记之间的内容：

```markdown
<!-- BEGIN WUYONG TASK INIT MANAGED SECTION -->
<!-- END WUYONG TASK INIT MANAGED SECTION -->
```

规则：

- 不存在标记时，在保留原文的前提下追加一次；
- 恰好一对且顺序正确时，只替换中间区域；
- 重复标记、缺少一端、逆序或嵌套时返回 `agents_managed_section_invalid`；
- 写入前在 manifest 记录原文件摘要和受管理区域版本，满足变更摘要要求；
- 重复运行不得重复插入；
- 用户修改受管理区域时，摘要不匹配并 fail closed；
- 用户修改受管理区域之外的内容时按原始 UTF-8 字节保留，包括 BOM、CRLF、尾空格和
  无尾换行；
- 区域只放项目画像、代码地图、知识、范围、风险与验证入口，不复制背景知识全文。
- 区域引用画像中的 `knowledge.domainLanguage` / `knowledge.decisionRecords`；术语必须标明
  `role` 与 `authoritySource`，Business Map projection 不成为平行事实源，用户维护文档
  仅作为明确的 authoritative input；
- 区域引用 `project.init-manifest.json#/freshness/inputs/profileProjection`，使术语与决策
  投影的新鲜度入口可见；
- 区域固定声明 Decision Record 三条件 `all` 与非空 Context、Decision、Consequences；
- 区域禁止创建空 `CONTEXT.md`、`ADR.md`、`docs/DECISIONS.md` 或 glossary 占位文件。
