# Source Registry Rules

通用字段：

```yaml
source_id:
title:
owner_or_vendor:
source_type:
source_scope:
url:
local_path:
captured_at:
published_at:
version:
related_object:
language:
usage_scope:
evidence_level:
review_status:
fetch_status:
license_or_terms:
quote_limit:
notes:
```

枚举建议：

```yaml
source_type:
  - official_webpage
  - datasheet
  - manual
  - whitepaper
  - standard
  - article
  - internal_doc
  - code_analysis
  - runtime_log
  - test_report
  - meeting_note
  - customer_feedback
  - training_material
  - unknown

source_scope:
  - public
  - internal
  - restricted

usage_scope:
  - public_output_allowed
  - internal_only
  - reference_only
  - do_not_quote

evidence_level:
  - official
  - official_public_page
  - official_public_marketing
  - primary
  - secondary
  - internal_claim
  - static_code_evidence
  - runtime_verified
  - business_verified
  - hardware_verified
  - unknown

review_status:
  - draft
  - review_required
  - reviewed
  - deprecated
  - conflict

fetch_status:
  - fetched
  - partial
  - failed
  - local_read
  - manual_input
  - unknown
```

治理规则：

- `source_id` 必须稳定且唯一。
- 同一 URL 或 local_path 重复时必须合并或标记冲突。
- `failed` source 不能支撑确定 claim。
- `partial` source 支撑的 claim 必须 `review_required`。
- `code_analysis` 默认 internal-only，不能直接进入公开输出。
- `restricted` source 不能标记为 `public_output_allowed`。
