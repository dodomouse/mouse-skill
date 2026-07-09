# Runner Primitives

First-version fixed primitives:

- sequential_pipeline
- fan_out
- barrier_join
- adversarial_verify
- generate_and_filter
- tournament
- loop_until_done
- retry_failed
- commit_range_scan
- branch_matrix_scan
- cache_lookup
- cache_store
- cache_invalidate
- worktree_prepare
- synthesize
- closeout

Unsupported primitives return `unsupported_workflow_primitive` or `planning_required`. The foundation must not run AI-generated arbitrary scripts by default.
