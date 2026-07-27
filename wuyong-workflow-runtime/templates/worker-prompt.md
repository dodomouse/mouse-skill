# Worker Prompt Template

Include task spec, workflow_id, run_id, slice_id, work_unit_id, role, scope, allowed_paths, no_touch, expected_output, verification_hint, fresh-minimal context policy, required worker-result schema and evidence requirements.

The host-provided Foundation assignment contract is authoritative. Return its exact `run_id`, `spawn_request_id`, `assignment_id`, `work_unit_id`, and `result_reference`. Return exactly one real delegation identity: `runtime_agent_id` XOR `spawn_call_id`. Do not invent, replace, or omit binding fields.

Each finding must use the v0.6 finding schema: finding_id, title, summary, scope, severity, confidence, claim_type, evidence_links, source_refs, affected_paths, requires_verifier, dedupe_key and status.

High or critical findings must include evidence_links or source_refs. `dedupe_key` may be empty; the orchestrator default is cross-work-unit dedupe and does not include work_unit_id unless the contract explicitly enables it. Role-only checklists are not evidence.

Do not commit, push, dump raw context, or write raw evidence outside ARTIFACT_ROOT.
