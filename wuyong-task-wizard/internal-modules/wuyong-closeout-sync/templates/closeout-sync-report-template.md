# Closeout Sync Report

## 1. 本阶段完成了什么

## 2. 实际改动

## 3. 证据与 artifact

## 3.1 Context Compression Status

- compression_status: not_needed / compressed / preserved_due_to_error / needs_full_output / blocked
- raw_artifact:
- compressed_observation:
- applied_rules:
- compression_feedback:
- error_fidelity_status:
- blocked_reason:

## 3.2 Runtime Output Sync Gate

- runtime_output_sync_status: synced / partial / blocked / not_started
- taco_cleaning_status: not_needed / compressed / preserved_due_to_error / needs_full_output / blocked
- token_savings_ledger_status: written / not_needed / blocked / unavailable
- context_record: CONTEXT_ROOT runtime-output-ledger.md / run runtime-output-sync.md
- artifact_record: ARTIFACT_ROOT artifact-manifest.json
- knowledge_record: KNOWLEDGE_ROOT proposal-only path / blocked reason
- outputs_missing_records:
- blocked_reason:

## 3.3 Token / Context Savings Metrics

- token_metric_status: unavailable / not_needed / metadata-only / blocked
- metric_source:
- commands_observed:
- estimated_input_tokens:
- estimated_output_tokens:
- estimated_saved_tokens:
- savings_pct:
- preserved_due_to_error_count:
- uncovered_big_output_count:
- artifact_missing_count:
- estimate_note: estimated tokens = ceil(chars / 4); this is not an exact tokenizer
- privacy_policy: metadata-only, telemetry disabled, network not used, raw artifact body not read by default
- blocked_reason:
- unavailable_reason:

## 3.4 Observation Helper Gate

- gain_metadata_status: not_needed / metadata-only / blocked
- rewrite_plan_status: not_needed / suggested / suggest-only / blocked
- explicit_wrapper_status: not_needed / explicit-approved / blocked
- taco_observation_coverage: pass / needs-review / blocked
- raw_artifact_link_status: present / not_needed / missing / blocked
- preserved_due_to_error_count:
- blocked_reason:

## 4. 已检查文件

## 5. 需要更新的文档

## 6. 不需要更新的文档

## 7. AGENTS.md / CLAUDE.md 同步建议

## 8. README / docs 同步建议

## 9. CONTEXT_ROOT 更新

## 10. KNOWLEDGE_ROOT proposal

## 11. 删除 / 过期信息处理

## 12. 风险与未处理项

## 13. 收尾写入选项

## 14. 下一步建议
