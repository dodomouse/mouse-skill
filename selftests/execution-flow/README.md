# Execution Flow Selftest

This directory contains deterministic synthetic material for validating the v0.8 execution skills as a document flow.

It does not access real projects, does not modify `CONTEXT_ROOT`, does not create raw evidence, and does not run destructive shell or git actions.

Entry point:

```bash
python3 scripts/run_execution_flow_selftest.py
```

Synthetic flow:

```text
operation-guardrails
-> tdd-slice
-> diagnose-loop
-> evidence-guardian
-> knowledge-distiller
-> skill-auditor
```

Generated output goes to a temporary directory unless `--keep-output` is provided.

For `v1.0-rc1`, this selftest is part of the default `scripts/run_all_checks.py` path and verifies the execution support skills without touching real repositories or context.
