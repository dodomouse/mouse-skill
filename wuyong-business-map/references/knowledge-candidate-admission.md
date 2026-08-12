# Knowledge Candidate Admission

在创建 Candidate Pack、执行 promotion、处理 supersession/conflict 或接入 Business Knowledge proposal 时读取。

Candidate schema owner 是 `templates/knowledge-candidate-pack.schema.json`。Pack 是 admission input，
不是事实层；原始 pack 与 decision artifact 分别保存于 `admission/candidates/` 和
`admission/decisions/`。

Admission 顺序是 source validation → claim provenance → identity → ontology → deduplication →
conflict → evidence qualification。结果仅为 `ADMIT|SUPERSEDE|CONFLICT|REVIEW_REQUIRED|REJECT`。
只有显式、evidence-backed supersession 可以替换旧 claim；冲突不得 last-write-wins。

Business Knowledge proposal 必须先转换成 origin=`business_knowledge` 的 Pack，默认保持
review_required。Code Map 静态证据不能设置 runtime/business verified；user input 必须保持
manual source identity。

重要业务/架构决定使用 `claim_type: decision`，可携带 rationale、alternatives、scope、effective_from、
supersedes 和 source refs；如果原始 ADR 已存在，只建立 source/claim/link，原 ADR 继续是环境事实源。
