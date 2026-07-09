# RTK CLI Output Compression

## Upstream Summary

- Project: RTK
- Repo: <https://github.com/rtk-ai/rtk>
- Local upstream checkout reviewed: `/Users/wuyong/workspace/rtk`
- Upstream commit reviewed: `55f998d08cd80ece970fe5e61eaae3533512288b`
- Review date: 2026-05-13

RTK is a command-output compression CLI. Its relevant architecture idea for aiskill is not the product surface itself, but the discipline of reducing command output before it enters an agent's working context while preserving error signals and a path back to the full raw output.

## No-Vendor Boundary

This repository must not vendor RTK Rust source, hook scripts, installers, shell profile patches, telemetry, analytics product code, package metadata, or generated wrappers.

RTK is upstream inspiration only. aiskill adoption must remain:

- Python deterministic modules.
- Standard repository selftests.
- `$wuyong-task-wizard` as the only public entry.
- `ARTIFACT_ROOT` for raw output and raw evidence.
- `CONTEXT_ROOT` for compressed Markdown, metadata, ledgers, manifests, summaries, and links.
- `KNOWLEDGE_ROOT` proposal-first for durable knowledge.

## Absorbable Capabilities

- Declarative filter DSL: aiskill can keep and extend its local `CompressionRule` schema for line filters, keep/strip patterns, first/last preservation, max-line caps, confidence, and priority.
- Command compression taxonomy: classify git, pytest, tsc, eslint, playwright, docker, JSON/NDJSON, package-manager, and file-listing output before deciding the compression path.
- Decision tree: prefer JSON summary for JSON payloads, NDJSON summary for streams, state-machine parsers for structured tool families, and conservative text filters for repetitive logs.
- Token savings ledger: store metadata-only input/output/saved token estimates and savings percentage, without adopting an economics dashboard.
- Tee/full-output recovery: every compressed context entry must retain an `ARTIFACT_ROOT` link to the full raw output or mark the link as required.
- Real fixture selftests: fixture-like output should prove error preservation, redaction, compression, recovery, and ledger behavior.
- Rewrite guard / suggest-mode: generate safe suggestions for observation wrapping, but never auto-rewrite commands, install hooks, or patch shell/profile/agent settings.

## Not Adopted

- RTK hook install or default auto-rewrite.
- RTK telemetry.
- RTK economics dashboard.
- RTK Rust CLI product shape.
- Ultra-compact default style that hides too much context.
- Any behavior that bypasses Policy Decision, Resume Gate, Verification Gate, or context/artifact routing.

## Local Integration Map

- `scripts/context_observation_compressor.py`: aiskill-native deterministic observation compressor with command taxonomy, JSON/NDJSON shape summaries, metadata-only savings ledger, hard `artifact_link` gate, full-output recovery state, RTK-inspired DSL fields, and suggest-only rewrite guard.
- `scripts/context_observation_taxonomy.py` and `scripts/observation_parsers/`: parser taxonomy for git, pytest, tsc, eslint, playwright, docker logs, JSON, and NDJSON; missing `artifact_link` blocks compression, and error-like JSON / NDJSON fields preserve failures.
- `scripts/context_observation_intake.py`: Observation Intake Layer that routes raw command output to `ARTIFACT_ROOT`, writes compressed Markdown/metadata to `CONTEXT_ROOT`, and appends a metadata-only runtime output ledger.
- `scripts/context_observation_gain.py`: metadata-only gain statistics from local event logs; no networking, telemetry, raw evidence reads, or economics dashboard.
- `scripts/observation_rewrite_plan.py`: suggest-only rewrite planner; plain `git status` suggestions prefer `git status --porcelain=v1 -b`; auto execution remains disabled.
- `scripts/wuyong_observe.py`: explicit-only streaming wrapper with timeout and cap metadata; raw output stays in `ARTIFACT_ROOT`, compressed observation / metadata can be written under `CONTEXT_ROOT/observations/`.
- `scripts/run_context_observation_compressor_selftest.py`: selftest for taxonomy, decision tree, DSL pipeline, ledger, recovery, suggest-mode, artifact-link requirement, and context/artifact boundaries.
- `scripts/run_observation_parser_taxonomy_selftest.py`: selftest for parser dispatch, human / porcelain git status, error-like JSON preservation, and missing artifact-link blocking.
- `scripts/run_context_observation_intake_selftest.py`: selftest for raw artifact routing, compressed context output, ledger fields, secret redaction, preserved errors, and uncovered big-output blocking.
- `scripts/run_context_observation_gain_selftest.py`, `scripts/run_observation_rewrite_plan_selftest.py`, `scripts/run_wuyong_observe_selftest.py`: selftests for metadata-only gain, suggest-only planning, explicit wrapper streaming, timeout, truncation, and context observation files.
- `upstream-audits/rtk-cli-output-compression.md`: audit and adoption plan.
- `$wuyong-task-wizard`: remains the only public route; compression is an internal Runtime Output Sync behavior.

## Adoption Priority

P0: DSL + artifact link + savings ledger.

P1: parser modules for git, pytest, tsc, eslint, playwright, docker, and JSON/NDJSON.

P2: rewrite plan suggest-mode.

P3: completed explicit observe wrapper hardening; it remains opt-in, policy-gated, non-hook, non-auto-rewrite, and not a public skill.

## Update Checklist

1. Re-read RTK upstream docs and source summaries before changing local behavior.
2. Update `upstream-audits/rtk-cli-output-compression.md` with date, commit, and concept changes.
3. Keep adoption no-vendor and aiskill-native.
4. Add or update deterministic selftests before expanding compression coverage.
5. Run:

```bash
python3 scripts/run_context_observation_compressor_selftest.py
python3 scripts/run_context_observation_intake_selftest.py
python3 scripts/run_all_checks.py --mode quick
```
