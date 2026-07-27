# Vertical Slice Plan

Flow: `expand → bounded batches → contract`

## Task Graph

| Slice | business_value | vertical_path | Depends On | dependency_status | blocked_by | integration_owner | demo_or_verify | Acceptance | Evidence | Rollback |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | ready | | | | | | |

`dependency_status: ready | blocked`

## Bounded Batches

| Batch | Slices | dependency_status | blocked_by | Contract Ready |
| --- | --- | --- | --- | --- |
| | | ready | | yes |

## Blockers

- blocked:
- decision request:
