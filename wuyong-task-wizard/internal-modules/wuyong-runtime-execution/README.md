# wuyong-runtime-execution

`wuyong-runtime-execution` is the runtime execution layer for workflow-runtime
work units. It validates an approved work unit, executes it through
`aiskill.runtime_bridge.execute(work_unit)`, and writes real execution evidence
to the configured artifact root.

Minimal validation:

```bash
python3 scripts/run_runtime_execution_selftest.py
python3 scripts/sync_skill_capabilities.py --check --skill wuyong-runtime-execution
python3 scripts/validate_skill_capabilities.py --schema --sync
```

Main CLI entry:

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-runtime-execution/scripts/executor.py validate-work-unit --work-unit <work-unit.json> --format json
python3 wuyong-task-wizard/internal-modules/wuyong-runtime-execution/scripts/executor.py execute-work-unit --work-unit <work-unit.json> --output <result.json> --format json
python3 wuyong-task-wizard/internal-modules/wuyong-runtime-execution/scripts/executor.py execute-work-unit --work-unit <work-unit.json> --strict-exit --format json
python3 wuyong-task-wizard/internal-modules/wuyong-runtime-execution/scripts/executor.py list-actions --format json
```

Raw stdout, stderr, API responses, logs, and state snapshots must stay in the
artifact root. The bridge returns artifact metadata by default and blocks
artifact roots outside the implementation `codex_artifact`, configured
`ARTIFACT_ROOT`, or temporary self-test roots.
