# References

本目录放 `wuyong-evidence-guardian` 的证据分流参考。

- raw evidence 优先进入 `ARTIFACT_ROOT`。
- `CONTEXT_ROOT` 只保存 evidence manifest、artifact links、hash、命令和结论。
- pass、partial、blocked、unverified 必须分开。

Additional references:

- `browser-session-artifacts.md`: browser automation, Web testing, screenshots, HAR, traces, console logs, DOM dumps, cookies, storage, tmux scrollback, terminal transcripts, and worker logs.
- `observational-context-compression.md`: terminal / worker / test / artifact listing output compression boundaries; raw evidence remains in ARTIFACT_ROOT and CONTEXT_ROOT receives compressed Markdown only.
