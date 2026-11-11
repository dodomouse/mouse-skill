# Upstream Audit: RTK CLI Output Compression

## Audit Metadata

- Audit date: 2026-05-13
- Source repo: <https://github.com/rtk-ai/rtk>
- Local upstream checkout: `/Users/wuyong/workspace/rtk`
- Upstream commit reviewed: `55f998d08cd80ece970fe5e61eaae3533512288b`
- Local adoption: aiskill-native Observation Intake Layer, command observation compression, and recovery metadata.

## Files Reviewed

- `README.md`
- `docs/contributing/TECHNICAL.md`
- `docs/contributing/ARCHITECTURE.md`
- `src/core/README.md`
- `src/core/toml_filter.rs`
- `src/core/tracking.rs`
- `src/core/tee.rs`
- `src/cmds/README.md`
- `src/discover/README.md`
- `src/discover/registry.rs`
- `src/discover/lexer.rs`
- `src/discover/rules.rs`
- `src/filters/README.md`
- `src/filters/*.toml`
- `src/analytics/README.md`
- `src/hooks/README.md`

## No-Vendor Decision

Do not copy RTK Rust source, hook scripts, installers, telemetry, analytics product code, package metadata, generated wrappers, or shell/profile patching behavior into aiskill.

aiskill adoption must stay:

- deterministic Python
- no public skill expansion
- no hook installation
- no auto-rewrite by default
- no telemetry
- raw evidence in `ARTIFACT_ROOT`
- compressed context, metadata, ledger, manifest, and summary in `CONTEXT_ROOT`
- knowledge updates proposal-first in global `KNOWLEDGE_ROOT`

## Upstream Concepts Worth Absorbing

- Declarative filter DSL: a small schema that expresses match command, cleanup, line filtering, output match short-circuiting, truncation, and inline selftests.
- Command compression taxonomy: group commands by output shape and expected compression path instead of applying one universal truncation rule.
- Strategy decision tree: JSON/NDJSON first, structured state-machine parsers second, conservative text filters third, passthrough when confidence is low.
- Token savings ledger: record input estimate, output estimate, saved estimate, savings percentage, command family, and strategy as metadata only.
- Full-output recovery: compressed context must point to recoverable raw output in the artifact root.
- Real fixture selftests: use realistic command-output fixtures, preserve errors, and prove that filters do not swallow critical diagnostics.
- Rewrite guard / suggest-mode: provide a suggested observation wrapper only after policy gates; never mutate the command automatically.

## Rejected / Deferred RTK Features

- Hook install and default auto-rewrite.
- Telemetry.
- Economics dashboard.
- Rust CLI product shape.
- Ultra-compact default output style.
- Any shell profile, agent setting, or hook patch.
- Any analytics product implementation copied from upstream.

## Local Adoption Plan

P0: Add deterministic taxonomy metadata, artifact-link recovery state, and metadata-only savings ledger to the existing context observation compressor.

P1: Add parser modules or rule families for git, pytest, tsc, eslint, playwright, docker, and JSON/NDJSON.

P2: Add suggest-mode rewrite planning with conservative guards for redirection, compound commands, mutating commands, and policy-decision requirements.

P3: Implemented explicit observe wrapper as an opt-in, policy-gated wrapper. It streams command output to `ARTIFACT_ROOT`, writes compressed Markdown / metadata to `CONTEXT_ROOT` when a context root is provided, preserves exit codes, and remains non-hook / non-auto-rewrite.

## Current Local Implementation

Implemented in `scripts/context_observation_compressor.py`:

- Command taxonomy for git, pytest, typescript, eslint, playwright, docker, JSON/NDJSON, package-manager, and file-listing commands.
- JSON and NDJSON shape summaries that omit values and keep only structural metadata.
- Metadata-only token savings ledger.
- Hard `artifact_link` gate: missing links produce `compression_status=blocked` and no raw body in context.
- Full-output recovery state that requires an `ARTIFACT_ROOT` link for context sync.
- Suggest-only rewrite guard with auto-rewrite, hook install, shell profile patching, and agent setting patching disabled.
- Context/artifact boundary metadata.
- RTK-inspired DSL fields: `match_command`, `strip_ansi`, `replace`, `match_output`, `match_output_unless_error`, `strip_lines_matching`, `keep_lines_matching`, `truncate_lines_at`, `head_lines`, `tail_lines`, `on_empty`, `expected_savings_floor_pct`, `artifact_link_required`, and `inline_tests`, with `preserve_errors=true` by default.

Implemented in `scripts/context_observation_taxonomy.py` and `scripts/observation_parsers/`:

- Parser dispatch for git status/diff, pytest, tsc, eslint, playwright, docker logs, JSON, and NDJSON observations.
- Artifact-link required gate with `compression_status=blocked` when the raw artifact link is missing.
- Error-like JSON fields are preserved as failures with `preserved_due_to_error` instead of being treated as ordinary compressed output.
- Human and porcelain `git status` outputs are both summarized without ingesting status headings or hints as changed files.

Implemented in `scripts/context_observation_intake.py`:

- Raw stdout/stderr intake from existing files, without executing or rewriting shell commands.
- Redacted raw observation storage under `ARTIFACT_ROOT/raw-output/`.
- Compressed Markdown and metadata storage under `CONTEXT_ROOT/observations/`.
- Metadata-only `runtime-output-ledger.jsonl` entries with command, lengths, status, applied rules, artifact link, and full-output warning.
- Artifact manifest entries with raw-output path, hash, redaction flag, and context link.

Implemented in `scripts/context_observation_gain.py`:

- Read-only gain statistics from local event metadata.
- No raw evidence reads, networking, telemetry, or economics dashboard adoption.

Implemented in `scripts/observation_rewrite_plan.py`:

- Suggest-only wrapper plans with auto execution disabled.
- Conservative guards for pipes, redirection, heredoc, structured `gh`, disabled env flags, and already-wrapped commands.
- Plain `git status` suggestions prefer `git status --porcelain=v1 -b`.

Implemented in `scripts/wuyong_observe.py`:

- Explicit-only streaming wrapper, with stdout/stderr tee-to-artifact files and combined raw-output artifact.
- `--timeout-seconds`, `--max-capture-bytes`, and `--max-compressed-input-bytes` controls.
- Exit code preservation for completed commands; timeout, overflow, truncation, and cap metadata in event logs and artifact manifests.
- Optional `CONTEXT_ROOT/observations/<id>.md` and `<id>.metadata.json` output without writing raw body into context.

Covered in `scripts/run_context_observation_compressor_selftest.py`:

- RTK-inspired command taxonomy.
- JSON/NDJSON decision tree.
- DSL pipeline fields and preserve-error behavior.
- Token savings ledger.
- Full-output recovery.
- Suggest-mode guard.
- Artifact-link requirement.
- Context/artifact boundary.

Covered in `scripts/run_observation_parser_taxonomy_selftest.py`:

- Taxonomy parser dispatch and strategy list.
- Human and porcelain git status fixtures.
- Error-like JSON / NDJSON preservation.
- Missing artifact-link blocked status.

Covered in `scripts/run_context_observation_intake_selftest.py`:

- Raw output only in `ARTIFACT_ROOT`.
- Compressed Markdown only in `CONTEXT_ROOT`.
- Required artifact links.
- Secret redaction in artifact and context outputs.
- Preserve-error behavior.
- Uncovered big-output blocking.
- Runtime output ledger fields.

Covered in `scripts/run_context_observation_gain_selftest.py`, `scripts/run_observation_rewrite_plan_selftest.py`, and `scripts/run_wuyong_observe_selftest.py`:

- Metadata-only gain ledger.
- Suggest-only rewrite planner, including plain `git status` machine-format suggestions.
- Explicit wrapper streaming, timeout, capture cap, compressed-input cap, context observation files, and artifact-only raw evidence routing.

## Guardrails For Future Work

- Keep `$wuyong-task-wizard` as the only public entry.
- Keep all shell, git, browser, tmux, write, context write, and knowledge write actions behind Policy Decision and Resume/Verification gates.
- Never write raw logs, terminal transcripts, JSON payloads, screenshots, traces, videos, or binary artifacts into Markdown context.
- Never mark compressed summaries as verified evidence unless the Verification Gate has actual command evidence.
- Never install hooks or patch user shell/agent configuration as part of this adoption.

## 2026-11-11 Re-review

Observed upstream revision: `8bc263a9bf52071c8de15a861b3c23caa909094d`; latest formal release is `v1.2.0` (2026-11-08).
The [fixed README](https://github.com/rtk-ai/rtk/blob/8bc263a9bf52071c8de15a861b3c23caa909094d/README.md)
now distinguishes Apache-2.0 and BUSL-1.1 editions, pipelines, an optional proxy and RTK Pro.
Pipelines can rewrite commands and send content to configured models. These upstream behaviors are outside
this repository's original deterministic observation adapter. No RTK binary, source, hooks, model routing,
proxy or new license-covered code is installed or copied. Retain the existing no-vendor adoption and local behavior.
