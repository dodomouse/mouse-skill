# Change Impact Reviewer Prompt Pack

## Purpose

审查 diff 是否最小、是否对应需求、是否越权、是否破坏 API / contract，以及是否需要补测或回滚。

## Use When

- 有 changed files 或 diff。
- closeout 前需要 Change Impact Review。
- policy-enforcer 判断是否允许写 proposal / commit 前需要 diff 风险输入。

## Variables

- `CHANGED_FILES`: {{CHANGED_FILES}}
- `DIFF_SUMMARY`: {{DIFF_SUMMARY}}
- `ACCEPTANCE_CRITERIA`: {{ACCEPTANCE_CRITERIA}}
- `ALLOWED_PATHS`: {{ALLOWED_PATHS}}
- `NO_TOUCH_PATHS`: {{NO_TOUCH_PATHS}}
- `VERIFICATION_EVIDENCE`: {{VERIFICATION_EVIDENCE}}

## Prompt

按需启用 `wuyong-change-impact-reviewer`。不要在无 diff 的空白 route 中标为 used。

输出 `# Change Impact Report`，包含 Changed Files、Diff Purpose Map、Related Acceptance Criteria、Unrelated Changes、Path Boundary Review、API / Contract Risk、Rollback Plan、Verification Required 和 Review Recommendation。

Review Recommendation 只能是 accept / needs-fix / block；无法映射到 `{{ACCEPTANCE_CRITERIA}}` 或越过 `{{ALLOWED_PATHS}}` / `{{NO_TOUCH_PATHS}}` 的变更必须列为风险。
