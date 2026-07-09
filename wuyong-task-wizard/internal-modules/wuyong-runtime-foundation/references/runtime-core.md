# Runtime Core

runtime core stores run_id, slice_id, wave_id and work_unit_id state under `ARTIFACT_ROOT/aiskill-runtime`.

It writes context-safe manifests to project context only when explicitly authorized, and routes raw logs, raw worker output, raw command output and validation output to artifact root.

It records policy decision linkage, verification gate linkage and completion decision, but it does not execute arbitrary shell commands and does not claim completion without Verification Gate evidence.
