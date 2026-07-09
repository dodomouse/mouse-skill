# Orphan Codex Takeover Protocol

## Core Rule

Do not continue execution before reconstructing state.

## Phase 1: Freeze

- no code changes
- no delete
- no reset
- no clean
- no commit
- no push
- no long-running jobs

## Phase 2: Read-Only Snapshot

Inspect:
- git status
- current branch
- recent commits
- diff stat
- changed files
- untracked files
- artifact directories
- logs
- test outputs
- README / AGENTS / project rules

## Phase 3: Reconstruct Intent

Output candidate task goals with evidence.
Never claim certainty unless supported.

## Phase 4: Risk Classification

- clean
- dirty-known
- dirty-unknown
- running-risk
- artifact-only
- context-missing

## Phase 5: User Decision

Ask user with numbered options:
1. only report
2. create context
3. plan-only
4. continue execution
5. stop
