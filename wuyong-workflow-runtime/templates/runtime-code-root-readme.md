# wuyong-workflow-runtime foundation runtime note

`wuyong-workflow-runtime` no longer owns a workflow-specific project runner.

Use `wuyong-runtime-foundation` instead:

```text
<IMPLEMENTATION_ROOT>/codex_context/wuyong-runtime-foundation/
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/
```

Workflow-specific artifacts may live under:

```text
<IMPLEMENTATION_ROOT>/codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/
```
