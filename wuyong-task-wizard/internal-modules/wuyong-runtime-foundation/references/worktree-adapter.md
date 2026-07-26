# Worktree Adapter

worktree adapter is a Git isolation adapter, not a worktree scheduler.

Read-only worktree scan is for branch, commit, tag, PR and commit range analysis. It may use detached read-only worktrees or lightweight git diff/show mode.

`readonly-scan` is policy-level read-only: foundation and callers commit not to modify target source, auto merge, commit or push. A Git worktree is not an OS-level immutable sandbox and does not isolate databases, processes, ports, environment variables, credentials or global caches. Stronger isolation needs a separate sandbox / container gate.

`create-readonly` requires `--policy-decision allow` or `--confirmed-readonly-scan`; otherwise it returns `policy_decision_required` and must not run `git worktree add`.

Cleanup is two-step: `cleanup-plan` reports the recorded path and recommended git command; `cleanup --policy-decision allow` may remove only recorded worktrees under `<runtime_root>/worktrees/`.

Worktree 隔离由风险驱动。多 agent 写、脏工作区、高风险改动或用户明确要求隔离时才建议 worktree；普通 `write_candidate` 默认使用 current workspace。Candidate patch worktree 仍受写授权约束。Worker agents 不 commit、不 push；auto merge 和 force push 禁止。
