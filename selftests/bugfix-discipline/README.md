# Bugfix Discipline Selftest

This selftest validates deterministic synthetic coverage for the bugfix discipline entrypoint.

It checks three cases:

- `ambiguous-bug`: information is insufficient, so output must list assumptions, missing information, at most five questions, and no direct fix.
- `reproducible-bug`: a bounded bug has reproduction steps, minimal failure, RED/GREEN, regression, and evidence.
- `risky-bugfix`: a no-touch path or dangerous command triggers a guardrail decision with `needs_user_decision` or `blocked`.

Run:

```bash
python3 scripts/run_bugfix_discipline_selftest.py
python3 scripts/run_bugfix_discipline_selftest.py --format json
```

The machine-readable result includes `status`, `checked_cases`, `problems`, and `warnings`.
