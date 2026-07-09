# Worktree Adapter

worktree adapter is a Git isolation adapter, not a worktree scheduler.

Read-only worktree scan is for branch, commit, tag, PR and commit range analysis. It may use detached read-only worktrees or lightweight git diff/show mode.

`readonly-scan` is policy-level read-only: foundation and callers commit not to modify target source, auto merge, commit or push. A Git worktree is not an OS-level immutable sandbox and does not isolate databases, processes, ports, environment variables, credentials or global caches. Stronger isolation needs a separate sandbox / container gate.

`create-readonly` requires `--policy-decision allow` or `--confirmed-readonly-scan`; otherwise it returns `policy_decision_required` and must not run `git worktree add`.

Cleanup is two-step: `cleanup-plan` reports the recorded path and recommended git command; `cleanup --policy-decision allow` may remove only recorded worktrees under `<runtime_root>/worktrees/`.

Candidate patch worktree is gated and only allowed for explicitly authorized write tasks. Worker agents do not commit or push. Auto merge is forbidden. Force push is forbidden.
