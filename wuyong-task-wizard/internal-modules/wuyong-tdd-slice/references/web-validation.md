# Web Validation Strategy

This reference absorbs useful external web-testing patterns without vendoring any third-party skill source.

Use it when a vertical slice includes browser-visible behavior, local web apps, static HTML, SPA flows, screenshots, console output, or E2E-style acceptance.

## Decision Tree

- Static HTML: inspect the file first; if selectors and behavior are obvious, write the smallest browser or DOM assertion.
- Dynamic web app with server already running: navigate, wait for rendered stability, inspect, then act.
- Dynamic web app without server running: define server lifecycle first, including command, port, readiness signal, shutdown, and log location.
- Authenticated or stateful browser flow: classify cookies, storage, profiles, screenshots, videos, HAR, and traces as raw evidence and route them to `ARTIFACT_ROOT`.

## Reconnaissance-Then-Action

1. Start or confirm the server lifecycle.
2. Navigate to the target URL.
3. Wait for stable rendered state, such as `networkidle`, a specific selector, URL, or visible text.
4. Capture a screenshot, DOM snapshot, accessibility tree, console output, or network summary as raw evidence.
5. Identify stable selectors from the rendered state.
6. Execute the smallest user-visible action and assert public behavior.
7. Store raw evidence in `ARTIFACT_ROOT`; store only summary, manifest, paths, hashes, and conclusions in `CONTEXT_ROOT`.

## Guardrails

- Do not inspect a dynamic DOM before waiting for stability.
- Do not call an API smoke test a UI or E2E pass.
- Do not save cookies, browser storage, profiles, videos, HAR, traces, screenshots, or full DOM dumps in Markdown-only context.
- Do not install browser tooling automatically unless the user authorized tool installation or the task contract already requires it.
- If external tools such as Playwright or agent-browser are used, record the exact command and version when available.
