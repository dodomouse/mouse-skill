# Trigger Eval Reference

This reference absorbs useful skill-creation evaluation patterns without copying any third-party skill source.

Use it when auditing a new or modified `wuyong-*` skill, especially changes to `description`, public entrypoints, routing matrix, prompt packs, or selftests.

## Required Cases

Each changed skill should have a small trigger eval note or deterministic selftest coverage with:

- at least 3 trigger prompts that should activate the skill
- at least 3 non-trigger prompts that should not activate it
- expected route, including canonical skill name when relevant
- whether the user is asked for a public menu choice or the skill stays internal
- pass / partial / blocked / unverified result

## Audit Questions

- Does the frontmatter description say when to use the skill, not only what it does?
- Is the trigger narrow enough to avoid stealing tasks from `wuyong-task-wizard`?
- Is the trigger broad enough to catch realistic user phrasing?
- Does the skill avoid asking users to choose internal skill names?
- Do examples and selftests cover both direct mentions and natural-language requests?
- If an external upstream pattern was adopted, is it represented as local policy or test coverage rather than vendored source?

## Output

Report:

- changed skill
- trigger cases and expected route
- non-trigger cases and expected route
- conflicts with canonical routing or legacy aliases
- missing selftest or prompt pack coverage
- recommendation: pass / partial / blocked / unverified
