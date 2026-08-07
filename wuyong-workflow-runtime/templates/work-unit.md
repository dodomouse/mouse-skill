# Work Unit Template

```yaml
work_unit_id: ""
role: ""
scope: ""
allowed_paths: []
no_touch: []
depends_on: []
risk_level: low | medium | high | critical | unknown
expected_output: ""
verification_hint: ""
fresh_context_policy:
  include:
    - task spec
    - managed admission contract
    - this work_unit
    - allowed/no-touch paths
    - relevant diff or paths
    - verification hint
  exclude:
    - full chat history
    - other worker raw output
    - unreviewed longform
status: pending | running | done | partial | blocked | unverified | out_of_scope
```
