# Verification Gap Rules

通用验证缺口结构：

```json
{
  "gap_id": "",
  "title": "",
  "related_claim_ids": [],
  "related_source_ids": [],
  "related_pages": [],
  "gap_type": "runtime | business | hardware | integration | environment | data | security | compliance | performance | compatibility | usability | documentation",
  "current_evidence": "",
  "required_evidence": "",
  "priority": "P0 | P1 | P2 | P3",
  "risk_if_unverified": "",
  "suggested_validation": "",
  "owner_suggestion": "",
  "review_status": "review_required"
}
```

规则：

- 缺口必须关联 claim、source 或 page。
- P0/P1 必须有 suggested_validation。
- 静态代码证据、内部口头结论、单次日志观察通常需要生成运行或业务验证缺口。
- 缺口关闭必须有实际 evidence，不得只靠文字确认。
