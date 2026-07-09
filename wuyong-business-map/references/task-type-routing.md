# Task Type Routing

任务类型：

- `kb_bootstrap`：创建目标知识库配置和逻辑文件 proposal。
- `public_source_ingest`：公开资料 source card、claim draft、adoption matrix。
- `internal_doc_ingest`：内部资料入库，默认 internal-only。
- `code_evidence_translation`：把静态代码证据转成业务知识候选和验证缺口。
- `system_evidence_translation`：把运行日志或测试报告转成运行观察和缺口。
- `claim_review`：检查 claim-source 映射、重复和权限。
- `source_review`：检查 source registry。
- `ontology_update`：更新 ontology proposal。
- `graph_build`：从 source / claim / page 派生 graph 草案。
- `graph_validate`：验证 nodes / edges / ontology / manifest。
- `document_generate`：生成文档草案和 sources / claims 附录。
- `verification_gap_review`：审查运行、业务、硬件、集成等缺口。
- `external_entity_public_source_review`：审查外部对象公开资料边界。
- `kb_quality_audit`：整体质量审计。
- `kb_index_rebuild`：重建索引 proposal 或授权写入。
- `kb_closeout`：长期维护 closeout。

路由规则：

- 没有目标 root 时，任务最多进入 plan/proposal。
- 资料入库前先 source_review。
- 图谱构建前先 claim_review 和 ontology 检查。
- 文档生成前先确认输出范围 public/internal。
