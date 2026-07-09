# Profile Schema

Profile JSON files let prompt packs receive a stable path and policy contract without passing every variable on the command line.

## Top-Level Fields

```json
{
  "schema_version": 1,
  "profile_name": "local-dry-run",
  "project": "synthetic-project",
  "roots": {
    "implementation_root": "/tmp/wuyong-synthetic/code",
    "context_root": "/tmp/wuyong-synthetic/context",
    "artifact_root": "/tmp/wuyong-synthetic/artifacts",
    "knowledge_root": "/tmp/wuyong-synthetic/knowledge"
  },
  "defaults": {
    "auto_commit": false,
    "auto_push": false,
    "allow_raw_evidence_in_context": false
  },
  "prompt_variables": {
    "PROJECT": "synthetic-project",
    "IMPLEMENTATION_ROOT": "/tmp/wuyong-synthetic/code",
    "CONTEXT_ROOT": "/tmp/wuyong-synthetic/context",
    "ARTIFACT_ROOT": "/tmp/wuyong-synthetic/artifacts",
    "KNOWLEDGE_ROOT": "/tmp/wuyong-synthetic/knowledge",
    "USER_GOAL": "Synthetic goal for prompt rendering selftest."
  }
}
```

## Required Rules

- `schema_version` must be `1`.
- All four roots must be present and non-empty.
- Root values in `prompt_variables` must match `roots`.
- `defaults.auto_commit` and `defaults.auto_push` should be `false` for repository examples.
- `defaults.allow_raw_evidence_in_context` must be `false`.
- Examples must not contain real private paths, customer data, tokens, cookies, passwords, private keys, or restricted material.
