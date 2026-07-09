# Claim Source Rules

通用 claim 结构：

```json
{
  "claim_id": "",
  "claim_text": "",
  "claim_type": "concept | workflow | spec | feature | compatibility | limitation | comparison | risk_boundary | sales_statement | api | configuration | evidence_gap | decision | process",
  "subject": "",
  "predicate": "",
  "object": "",
  "source_ids": [],
  "evidence_level": "",
  "review_status": "review_required",
  "allowed_usage": "draft_only | internal | public",
  "runtime_verified": false,
  "business_verified": false,
  "hardware_verified": false,
  "public_output_allowed": false,
  "notes": ""
}
```

- 参数 claim 必须有 source_id。
- 公开输出 claim 不得引用 internal_only / restricted source。
- failed source 不能支撑确定 claim。
- partial source 支撑的 claim 必须 review_required。
- static_code_evidence 不能 runtime_verified true。
- 销售表达不能伪装成技术事实。
- 外部对象公开资料不能写成主观优劣判断。
- review_required 不能进入对外正式文档的确定结论。
