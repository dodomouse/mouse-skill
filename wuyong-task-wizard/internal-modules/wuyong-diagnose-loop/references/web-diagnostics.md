# Web Diagnostics Strategy

This reference absorbs useful web automation and testing patterns without copying any third-party skill source.

Use it when a failure involves a web UI, local dev server, SPA rendering, browser automation, screenshots, console logs, network calls, auth state, selectors, or E2E timing.

## Failure Classification Addendum

- `environment`: browser binary missing, port conflict, server cannot start, dependency install missing, certificate/proxy issue.
- `test-fixture`: seed data, auth state, mock service, clock, viewport, feature flag, or test account problem.
- `autotest-bug`: selector drift, missing wait, brittle timing, wrong viewport, stale page object, incorrect assertion.
- `product-bug`: user-visible behavior violates acceptance after environment, fixture, and harness risks are controlled.
- `unknown`: rendered state or network evidence is insufficient.

## Diagnose Loop

1. Reproduce with the exact server command, URL, viewport, auth state, and browser/tooling command.
2. Confirm server lifecycle: startup command, readiness condition, port, logs, and shutdown behavior.
3. Wait for stable rendered state before DOM inspection, screenshots, accessibility snapshots, console capture, or network capture.
4. Minimize to the smallest route, selector, user action, or network call that still fails.
5. Form at most three hypotheses across product behavior, selector/timing, server lifecycle, browser state/auth, and network/API.
6. Collect raw evidence into `ARTIFACT_ROOT`: screenshots, videos, HAR, traces, console logs, DOM dumps, accessibility snapshots, and browser state summaries.
7. Run the smallest regression command after the fix and record pass / partial / blocked / unverified honestly.

## Guardrails

- Do not treat a missing browser, missing dev server, port conflict, or unauthenticated profile as a product fix.
- Do not leave debug waits, broad selectors, or console logging in product code unless they are intentional behavior.
- Do not store cookies, localStorage, sessionStorage, browser profiles, HAR, screenshots, traces, or videos in Markdown-only context.
- If external tools such as Playwright or agent-browser are used, record the exact command and keep generated raw artifacts out of `CONTEXT_ROOT`.
