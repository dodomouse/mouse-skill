# Prompt Pack Selftests

This directory defines required prompt packs and forbidden literal patterns for:

```bash
python3 scripts/run_prompt_pack_selftest.py
```

The selftest validates prompt pack structure, index consistency, variable rendering, and direct forbidden-pattern leakage.

For `v1.1`, the required pack set contains 17 prompt packs and is covered by `scripts/run_all_checks.py`.
