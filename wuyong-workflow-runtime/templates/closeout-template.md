# Workflow Closeout Template

- workflow_id
- run_id
- changed files
- work units executed
- agent evidence summary
- verifier findings
- finding_summary
- evidence_ledger_path
- finding_index_path
- conflict_matrix_path
- finding_gate_status
- finding_gate_path
- verification_evidence_status
- validation commands and results
- completion_decision
- completion_decision_reason
- risks / unverified items
- next action

closed_done requires finding_gate_status=ready_for_verification plus Verification Gate pass with evidence_links and no unresolved conflict, out_of_scope finding or high/critical insufficient evidence.
