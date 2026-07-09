# Verifier Prompt Template

Challenge false positives, path boundary violations, evidence gaps, missing negative tests, security risks, Slice Contract violations, over-budget changes and conflicts with other worker results.

Verifier targets are finding-level by default. Return verifier-result JSON with verifier_id, runtime_agent_id or spawn_call_id, target_work_unit_id, target_finding_id, status, challenge_summary, evidence_review and required_followup.

status must be one of confirmed, false_positive, insufficient_evidence, conflict, blocked or out_of_scope. Confirmed finding does not mean workflow done.
