# Playdown Integration

`wuyong-task-playdown` owns vertical sequencing and keeps `active_slice_limit: 1`.

Profile changes apply only to the current active slice:

```yaml
profile_decision:
  previous_profile:
  selected_profile:
  decision_reason:
  applies_to_slice:
  inherited_to_next_slice: false
```

Plan-only playdown uses zero agents. Formal playdown execution defaults to `full`. Large semantic shard slices may temporarily upgrade to `ultra`; ordinary later slices may return to `full`.

Playdown keeps `active_slice_limit: 1`; profile changes never make different slices run concurrently. Within the current active slice, explicit full / ultra / workflow intent must pass Delegation Decision Gate and materialize work units after preflight.

At each active slice boundary:

- clean up or close prior habit-managed agents
- run Agent Pool Continuity Gate
- update Active Agent Pool Record
- materialize current slice ready work units
- compute serialization waves and runnable width
- request spawn driver only when real host delegation is available

After every worker wave, worker close / cleanup, Serial Critical Section entry / exit, and resume, re-run continuity gate. A Serial Critical Section covers single-writer integration, shared file writes, task state updates, publish preparation and synthesis.

After a critical section, if `>=2` readonly verifier / auditor units remain materializable, refill the real agent pool with a Verifier / Auditor Wave or record Downshift Record. Missing or unknown host support is `host_capability_required`. role-only checklist, same-session role play, reviewer persona and unverified worker summaries cannot count as active agent evidence.
