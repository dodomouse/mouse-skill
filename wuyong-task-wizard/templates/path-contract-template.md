# Path Contract

## Paths

- IMPLEMENTATION_ROOT:
- CONTEXT_ROOT:
- ARTIFACT_ROOT:
- KNOWLEDGE_ROOT:
- TARGET_PLATFORM:

## Root Layout Status

- CONTEXT_ROOT:
  - exists:
  - governance:
  - layout_status:
  - migration_status:
  - project_slug:
  - task_id:
  - run_id:
  - runtime-output-ledger.md:

- ARTIFACT_ROOT:
  - exists:
  - governance:
  - layout_status:
  - initialization_status:
  - project_slug:
  - task_id:
  - run_id:
  - artifact-manifest.json:
  - taco_cleaning_metadata:

- KNOWLEDGE_ROOT:
  - exists:
  - governance:
  - layout_status:
  - write_policy:
  - project_slug:
  - task_id:
  - run_id:
  - proposal-only runtime records:

## Existing Governance

- README.md:
- AGENTS.md:

## Decision

- 遵守已有规范:
- migration proposal:
- 初始化:
- blocked:

## Write Rules

- CONTEXT_ROOT remains Markdown-only.
- ARTIFACT_ROOT stores raw evidence.
- KNOWLEDGE_ROOT defaults to knowledge-update-proposal unless user confirms a write under existing README.md / AGENTS.md governance.
- Every task output must pass TACO-inspired cleaning before it is written to CONTEXT_ROOT or KNOWLEDGE_ROOT proposal.
- Runtime outputs are recorded in CONTEXT_ROOT runtime-output-ledger / per-run runtime-output-sync, ARTIFACT_ROOT artifact-manifest, and KNOWLEDGE_ROOT proposal-only records or blocked reason.
