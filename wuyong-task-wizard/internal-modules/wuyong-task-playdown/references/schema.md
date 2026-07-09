# wuyong-task-playdown Schema

本文件固定 slice-first playdown 的最小机器可读结构。旧 Supervisor / Worker 文件总线只作为可选执行实现，不是默认 schema。

## Pipeline

```json
{
  "pipeline_id": "playdown-001",
  "pipeline_mode": "manual-step | auto-readonly | auto-within-contract | full-auto-playdown",
  "default_mode": "auto-readonly",
  "active_slice": "slice-001",
  "pipeline_status": "pending | running | done | partial | blocked | unverified | out_of_scope",
  "slice_progress_ledger": {
    "lifecycle_event": "slice_start | slice_complete | resume | checkpoint",
    "current_slice_index": 1,
    "total_slice_count": 1,
    "current_slice_id": "slice-001",
    "current_slice_summary": "code-map: Build a code map for the target area",
    "previous_slice_id": null,
    "next_slice_id": null,
    "may_advance_to_next_slice": false,
    "slices": []
  },
  "slices": [
    {
      "slice_id": "slice-001",
      "slice_type": "code-map",
      "primary_goal": "Build a code map for the target area",
      "primary_output": "Code Map",
      "allowed_reads": [],
      "allowed_writes": [],
      "allowed_files": [],
      "no_touch": [],
      "max_change_budget": {
        "max_modified_files": 0,
        "dependency_changes_allowed": false,
        "database_changes_allowed": false,
        "global_config_changes_allowed": false,
        "lockfile_changes_allowed": false
      },
      "verification_command": "",
      "done_when": "Code map covers requested target and evidence references are listed",
      "stop_when": [],
      "evidence_required": [],
      "continuation_policy": "auto-readonly",
      "status": "pending"
    }
  ]
}
```

## Status

Slice status:

- `pending`
- `running`
- `done`
- `partial`
- `blocked`
- `unverified`
- `out_of_scope`

Pipeline rules:

- Only `done` advances to the next slice.
- Every `slice_start`, `slice_complete`, `resume`, and `checkpoint` event must print a `Slice Progress Ledger` with the complete `slices` list and current slice index / total count.
- `partial`, `blocked`, `unverified`, and `out_of_scope` stop the pipeline. failed / blocked / unverified / out_of_scope stops the pipeline.
- Missing verification or equivalent acceptance means final status is at most `unverified`.
- failed verification / 验证失败 stops the pipeline before `test-complement` or `closeout-proposal`.
- Change budget overflow means `out_of_scope`.
- Product / business judgment means `blocked`.

## Default Pipeline

1. `code-map`
2. `interface-design`
3. `vertical-slice`
4. `test-complement`
5. `closeout-proposal`

## Auto-Continue

- `manual-step`: stop after every slice.
- `auto-readonly`: read-only done slices may continue; default.
- `auto-within-contract`: write within confirmed contract only after user authorization.
- `full-auto-playdown`: explicit user confirmation only; still one active slice at a time.

## Slice Progress Ledger

Required fields:

- `lifecycle_event`
- `pipeline_id`
- `current_slice_index`
- `total_slice_count`
- `current_slice_id`
- `current_slice_summary`
- `previous_slice_id`
- `next_slice_id`
- `may_advance_to_next_slice`
- `slices`

The `slices` field must contain the complete slice list, not only the active slice. Each listed slice must include `slice_id`, `slice_type`, `primary_goal`, `primary_output`, `status`, `verification_summary`, and `auto_continue_allowed`.

## Write Slice Gate

A write slice is blocked until it has:

- `allowed_files`
- `no_touch`
- `max_change_budget`
- `verification_command`
- `done_when`
- `stop_when`

## Closeout

`closeout-proposal` is proposal-only by default. It does not commit, push, or write verified knowledge unless separately authorized.

Default closeout restrictions:

- no automatic commit
- no automatic push
- no automatic knowledge write
