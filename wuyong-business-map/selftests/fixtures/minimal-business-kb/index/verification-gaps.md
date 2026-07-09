# Verification Gaps

```json
[
  {
    "gap_id": "GAP-001",
    "title": "Runtime validation needed for static code evidence",
    "related_claim_ids": ["CLM-002"],
    "related_source_ids": ["SRC-002"],
    "related_pages": ["PAGE-001"],
    "gap_type": "runtime",
    "current_evidence": "static_code_evidence",
    "required_evidence": "runtime test report or observed run evidence",
    "priority": "P2",
    "risk_if_unverified": "Static evidence may be mistaken for runtime verified behavior.",
    "suggested_validation": "Run a target-environment validation command and record evidence.",
    "owner_suggestion": "knowledge maintainer",
    "review_status": "review_required"
  }
]
```
