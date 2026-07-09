# CI Selftests

This directory records the named checks that `scripts/run_all_checks.py` must cover.

The CI workflow runs deterministic local validation only. It does not push, commit, use secrets, access real projects, or write to `CONTEXT_ROOT`.

For `v1.0-rc1`, CI and local release validation both rely on:

```bash
python3 scripts/run_all_checks.py --include-install
```
