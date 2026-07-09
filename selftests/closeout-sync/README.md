# Closeout Sync Selftest

This directory contains deterministic synthetic fixtures for validating `wuyong-closeout-sync`.

Entry point:

```bash
python3 scripts/run_closeout_sync_selftest.py
```

The selftest does not call an LLM, does not access real projects, and does not write to `CONTEXT_ROOT`. It verifies four synthetic cases:

- feature complete: outputs README/docs/AGENTS/context/knowledge proposal checks.
- bugfix complete: outputs bugfix report, evidence manifest, context update, and knowledge proposal.
- stale docs detected: outputs needs-review and does not automatically delete or rewrite docs.
- final deliverable persistence: blocks final response until project-local context and artifact records include the final output.
