# Minimal Resume Load Plan

Task Context owns the only resume bootstrap contract. It starts with the canonical snapshot, bound
workflow state, workspace drift, lease state and artifact-links manifest. It does not load task cards,
run records, session-renewal handoffs or history.

```yaml
resume_bootstrap: minimal
raw_evidence_loaded_by_link_only: true
load_additional_context_on_demand: true
full_history_default: false
all_skill_documents_default: false
```

Raw logs, screenshots, trace payloads, terminal transcripts, secrets, full history and all skill documents
are forbidden bootstrap loads. Additional context is read only when the resumed objective requires it.
