# Profile Selftests

This directory defines required synthetic profile examples and forbidden literal patterns for:

```bash
python3 scripts/run_profile_selftest.py
```

The selftest validates profile schema, profile rendering, and the absence of real paths or secret-like values in examples and rendered output.

For `v1.0-rc1`, profile selftests are required before release tagging and are also covered by `scripts/audit_skill_cluster.py --include-all-checks`.
