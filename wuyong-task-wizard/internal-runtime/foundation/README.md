# Internal Runtime Foundation

Unregistered deterministic package used by Managed Workflow and Verification. It is not a routable Module and is never loaded for ordinary Direct Execution.

Retained deterministic functions include runtime state/CAS, assignment and worker identity binding, path-conflict checks, unknown-outcome reconciliation, result cache, bounded subprocesses, secure evidence files, digest-bound verification execution, read-only worktree adapters, schemas and deployable project-local runtime assets.

`assets/runtime/` is a repo-private, unregistered deterministic package. It is
invoked from this canonical source path and is never copied into project
`codex_context`. `scripts/init_project_runtime.py` creates admitted project-local
state and evidence roots only; raw evidence remains under `ARTIFACT_ROOT`.
