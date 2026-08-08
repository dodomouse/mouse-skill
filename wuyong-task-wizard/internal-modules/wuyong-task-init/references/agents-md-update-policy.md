# AGENTS.md Update Policy

只维护以下成对标记之间的内容：

```markdown
<!-- BEGIN WUYONG TASK INIT MANAGED SECTION -->
<!-- END WUYONG TASK INIT MANAGED SECTION -->
```

规则：

- 不存在标记时，在保留原文的前提下追加一次；
- 恰好一对且顺序正确时，只替换中间区域；
- 非重叠重复区段和能由标准 managed heading 唯一定位的单 marker 损坏自动合并修复；
- 修复或替换既有 managed 内容前，用内容摘要命名的项目内备份保留旧字节；
- 逆序、嵌套或无法确定用户内容边界时返回 `agents_managed_section_boundary_ambiguous`；
- 写入前在 manifest 记录原文件摘要和受管理区域版本，满足变更摘要要求；
- 重复运行不得重复插入；
- 用户修改受管理区域时，边界明确则备份并重建；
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

单个 marker 缺失时，只有剩余内容与当前确定性 managed template（仅缺该 marker）逐字节匹配，
才属于可无歧义修复。仅出现标准 heading 不足以证明边界；若 marker 后还存在第二个用户 heading
或其他尾随内容，返回 `agents_managed_section_boundary_ambiguous`，不得改写活动 `AGENTS.md`。
