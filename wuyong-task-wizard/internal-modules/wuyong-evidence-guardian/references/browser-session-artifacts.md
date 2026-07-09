# Browser And Session Artifact Routing

This reference absorbs useful browser automation and tmux session patterns without copying any third-party skill source.

Use it when evidence comes from local web app testing, browser automation, CDP sessions, Playwright, agent-browser, tmux, terminal panes, REPLs, external agent sessions, or long-running workers.

## Raw Artifacts

Store these in explicit `ARTIFACT_ROOT`, never directly in Markdown-only `CONTEXT_ROOT`:

- screenshots, videos, PDFs generated from pages
- HAR files, network captures, request/response dumps
- browser traces, profiles, Web Vitals JSON
- console logs, page errors, full DOM dumps, accessibility snapshots
- cookies, localStorage, sessionStorage, browser profiles, auth state files
- tmux scrollback, pane captures, terminal transcripts, REPL history, worker logs

## Markdown Context

Markdown context may store only:

- artifact relative path
- hash if available
- command that produced the artifact
- timestamp or run id
- short sanitized summary
- pass / partial / blocked / unverified conclusion
- redaction note when secrets, cookies, tokens, or sensitive material data may be present

## Secret And Data Handling

- Do not paste cookies, tokens, API keys, private keys, session storage, or credentials into Markdown.
- Mark evidence as `sensitive` when it may contain auth state, sensitive material, customer data, or user data.
- Prefer summaries and hashes over raw excerpts.
- If a raw artifact is too sensitive to retain, record that it was discarded, why, and what lower-risk evidence remains.
