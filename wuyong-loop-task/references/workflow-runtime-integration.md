# Workflow Runtime Integration

`wuyong-loop-task` prepares the facade layer. `wuyong-workflow-runtime` remains the execution and orchestration facade.

Recommended downstream path:

1. Convert the loop task contract to a Slice Contract or workflow compiler input.
2. Compile with pattern `loop-until-done-skeleton`.
3. Validate the Workflow Runtime Contract.
4. Run dry planning to emit host-mediated prompt/result paths.
5. Host delegates real worker and verifier tasks.
6. Ingest results with workflow-runtime commands.
7. Evaluate loop iteration and update state.
8. Run Verification Gate before any done claim.

Relevant workflow-runtime commands:

```bash
python3 wuyong-workflow-runtime/scripts/workflow_pattern_compiler.py compile-from-slice --slice-contract <slice.json> --pattern loop-until-done-skeleton --max-iterations <n> --output <contract.json> --format json
python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py validate-contract --contract <workflow-contract.json> --format json
python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py initialize-loop --workflow-state <workflow-state.json> --format json
python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py plan-next-iteration --workflow-state <workflow-state.json> --format json
python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py export-loop-delegation --workflow-state <workflow-state.json> --iteration-id <iteration-id> --format json
python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py ingest-loop-result --workflow-state <workflow-state.json> --iteration-id <iteration-id> --result <result.json> --format json
python3 wuyong-workflow-runtime/scripts/workflow_orchestrator.py evaluate-loop-iteration --workflow-state <workflow-state.json> --iteration-id <iteration-id> --format json
```

Do not treat workflow route packets, resume packets, cache hits or loop stop as completed work. Final done stays gated by Verification Gate.
