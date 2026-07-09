# Root Initialization README Template

Use `root-initialization-readme-template.md` when `wuyong-task-wizard` initializes an ungoverned root after user confirmation. The initialization must be non-destructive. Do not overwrite an existing `README.md` or `AGENTS.md`; if the root is already initialized, read and obey the existing rules instead.

## CONTEXT_ROOT README Requirements

- State that this root is Markdown-only.
- Store only task cards, handoff, run summaries, decisions, closeout reports, evidence manifests, artifact links, docs sync proposals, knowledge update proposals, and task-kb Markdown files.
- Require `runtime-output-ledger.md` and per-run `runtime-output-sync.md` to record every task output after TACO-inspired cleaning.
- Explicitly forbid raw logs, screenshots, traces, terminal transcripts, JSON payloads, video, binary evidence, secrets, tokens, cookies, passwords, and private keys.
- Point raw evidence to ARTIFACT_ROOT.
- Define the default project/task/run layout: `<project_slug>/tasks/<task_id>/runs/<run_id>/`.
- Explain that task-kb is task-scoped and not the long-term knowledge base.

## ARTIFACT_ROOT README Requirements

- State that this root stores raw evidence and generated artifacts.
- Store logs, screenshots, traces, DOM dumps, terminal transcripts, JSON payloads, videos, generated binaries, and other raw outputs.
- Require every run to maintain `artifact-manifest.json` with hash, source command, capture time, related CONTEXT_ROOT manifest link, and retention note.
- Require every raw artifact linked from runtime output records to include TACO cleaning status and redaction status metadata.
- Explicitly forbid secrets, tokens, cookies, passwords, private keys, and unauthorized sensitive material.
- Define the default project/task/run layout: `<project_slug>/<task_id>/<run_id>/`.
- Explain that CONTEXT_ROOT should only link to artifact paths, hashes, commands, and conclusions.

## KNOWLEDGE_ROOT README Requirements

- State that this root is for durable, reviewed knowledge.
- Require knowledge entries to distinguish verified, assumptions, not-knowledge, and review_required.
- Default to proposal-first writes; real knowledge backfill requires numbered user confirmation.
- Store runtime knowledge candidates as proposal-only records linked from `CONTEXT_ROOT` runtime-output-ledger; do not treat them as verified knowledge until confirmed.
- Explicitly forbid task timelines, handoff, run summaries, raw evidence, logs, screenshots, traces, terminal transcripts, JSON payloads, binary evidence, secrets, tokens, cookies, passwords, and private keys.
- Define the default project layout only when no existing governance is present: `projects/<project_slug>/`.
- Point task process records to CONTEXT_ROOT and raw evidence to ARTIFACT_ROOT.
