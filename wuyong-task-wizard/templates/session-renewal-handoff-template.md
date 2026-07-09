# Session Renewal Handoff

## Identity
- task_no:
- task_id:
- previous_run_id:
- handoff_reason:
- context_epoch:
- observed_context_compression_count:
- wizard_compression_count:
- generated_at:

## Current Goal

## Current State
- completed:
- in_progress:
- pending:
- active_route_id:
- active_route_skills:
- habit_mode:
- supervisor_mode:

## Safety Boundary
- implementation_root:
- task_context_root:
- context_root:
- artifact_root:
- knowledge_root:
- allowed_paths:
- no_touch_paths:
- write_policy:
- git_policy:

## Changed Files / Diff Summary

只写摘要，不贴完整 diff。

## Evidence Links
- runtime_output_sync:
- evidence_manifest:
- artifact_manifest:
- raw_logs:
- screenshots:
- test_outputs:

## Verification State
- last_commands:
- last_results:
- acceptance_matrix_status:
- known_failures:
- unverified_items:

## Active Process / Worker State
- long_running_commands:
- browser:
- tmux:
- broker:
- workers:
- lease:

## Next Minimum Step

新会话恢复后第一步应该做什么。

## Forbidden Next Steps

新会话恢复前不得做什么。

## Minimal Resume Command

在新 Codex 对话中只输入这一行：

```text
使用 $wuyong-task-wizard <task_no>
```
