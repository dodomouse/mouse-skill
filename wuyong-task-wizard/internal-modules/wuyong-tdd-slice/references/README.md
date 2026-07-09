# wuyong-tdd-slice References

Use this skill only after a vertical slice has a narrow scope, acceptance criteria, evidence plan, and rollback boundary.

TDD slice status must stay honest:

- `pass`: public behavior verified by the stated command.
- `partial`: some behavior or evidence is missing.
- `blocked`: execution cannot continue without a dependency, decision, environment, or fixture.
- `unverified`: implementation or reasoning exists, but no valid verification command ran.

Raw evidence belongs in `ARTIFACT_ROOT`. Markdown context stores only summary, evidence manifest, and artifact links.

Additional references:

- `web-validation.md`: local web app, SPA, static HTML, browser interaction, screenshot, console, network, and rendered DOM validation strategy.
