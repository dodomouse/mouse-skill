# Surgical Diff Check

- Every changed line traces to bug.
- No drive-by refactor.
- No unrelated style changes.
- No speculative abstraction.
- No unrelated comment edits.
- Only remove orphans created by this change.

## Wuyong Check

- diff 是否只落在 allowed paths。
- diff 是否触碰 no-touch paths。
- tests/assertions 是否覆盖 bug reproduction 和 success criteria。
- regression 是否跑过并记录 evidence manifest / artifact links。
