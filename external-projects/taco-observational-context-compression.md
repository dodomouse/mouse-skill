# TACO Observational Context Compression

## Upstream Summary

- Project: TACO
- Repo: <https://github.com/multimodal-art-projection/TACO>
- Paper: <https://arxiv.org/abs/2604.19572>
- License: Apache-2.0

TACO targets terminal agents whose raw observations grow too large across multi-turn work. Its core idea is to preserve decision-critical signals while compressing repetitive terminal output through reusable structured rules, feedback, confidence counters and uncovered-output signals.

## Why Relevant To aiskill

Wuyong Skill Cluster already separates `CONTEXT_ROOT` and `ARTIFACT_ROOT`: Markdown context should contain summaries, handoff, manifests and links, while raw logs and large outputs remain in artifacts. TACO's observation compression idea fits this boundary, especially for long Managed Workflow runs, package installs, test output, browser evidence listings and worker progress.

## Adopted Concepts

- Safe output filter chain: clean ANSI/banner first, preserve errors, compress only clearly repetitive output.
- `CompressionRule` schema with trigger regex, keep/strip patterns, first/last line preservation, priority, confidence and counters.
- Seed rules for common noisy outputs.
- Explicit compression feedback such as `need_full_output` when a compressed summary hides important details.
- `uncovered_big_output` signal when a long output has no matching rule.
- Metadata-only event log for compression decisions.

## Not Adopted Components

- Harbor framework.
- Terminus agent runtime and parser format.
- Online LLM planner/evolver in deterministic CI.
- Upstream cache implementation.
- Raw terminal logs in Markdown context.
- Third-party source files or package metadata.

## Local Integration Map

- `scripts/context_observation_compressor.py`: offline deterministic compressor.
- `scripts/run_context_observation_compressor_selftest.py`: local selftest.
- `templates/context-compression-rule/`: proposed rule schema and template.
- `templates/context-compression-rule/README.md`: complaint and `need_full_output` protocol.
- `wuyong-task-wizard/internal-modules/wuyong-artifact-provenance/MODULE.md`: evidence and context/artifact boundary.
- `wuyong-task-wizard/SKILL.md`: Final Reporting and completion-status boundary.
- `wuyong-workflow-runtime/references/runner-contract.md`: Worker result and raw-output policy.

## Update Checklist

1. Review upstream README, LICENSE and `src/harbor/agents/terminus_2/compression/`.
2. Update `upstream-audits/taco-observational-context-compression.md` with date, upstream commit and changed concepts.
3. Decide whether local seed rules need updates.
4. Keep any new local rule deterministic and conservative.
5. Run:

```bash
python3 scripts/run_context_observation_compressor_selftest.py
python3 scripts/audit_skill_cluster.py
python3 scripts/run_all_checks.py
```

## License / Attribution Note

This repository does not vendor TACO. The local implementation is an aiskill-native deterministic compressor inspired by TACO's public design and Apache-2.0 licensed upstream documentation/code structure. Any future source copy requires explicit Apache-2.0 attribution and repository governance approval.
