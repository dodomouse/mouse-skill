# Autotest MVP Playbook

Use this playbook when a task needs a minimal but real automated-test path before a full test platform exists.

## Inputs

- Goal and user-visible behavior.
- Allowed implementation paths.
- Current test runner or confirmation that none exists.
- Existing fixtures, logs, screenshots, traces, or reproduction steps.
- Acceptance criteria and blocked/unverified boundaries.

## Flow

1. Run `wuyong-hmex-intake` to capture the Human request, Machine context, Evidence requirements, and eXceptions.
2. Run `wuyong-code-map` to identify files, contracts, and likely test boundaries.
3. Run `wuyong-interface-designer` if the test depends on an API, CLI, file format, UI state, or data contract.
4. Run `wuyong-testcase-normalizer` to turn loose repro material into deterministic test cases.
5. Plan the smallest implementation with `wuyong-vertical-slice-planner`.
6. Use `wuyong-evidence-guardian` to record command output, artifacts, and the evidence manifest.
7. Use `wuyong-knowledge-router` only for stable findings that should become future reusable knowledge.

## MVP Acceptance

- At least one command can be run repeatedly.
- The command has a clear expected pass/fail signal.
- Fixtures or inputs are named.
- Raw evidence is kept outside Markdown-only context.
- Partial, blocked, and unverified outcomes are clearly separated.

## Output

Use `templates/work-order/template.md` for the execution plan and `templates/evidence-manifest/template.md` for validation records.
