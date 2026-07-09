# RELEASE_NOTES_V4.3

## Scope

- capability metadata
- derived capability registry
- schema-backed validation
- trigger eval hardening
- routing consistency
- risk metadata hardening
- cross-platform CI hardening

## Source of Truth

- `wuyong-skill-versions.md` remains the source of truth for repo-managed skill name, path, and version.
- `skill.capability.json` is machine-readable supplemental metadata for scheduling, routing, risk, and validation.
- `registry/wuyong-skill-capabilities.json` is a derived index generated from the version registry and per-skill metadata. It is not a source of truth.

## Migration

When adding or updating a repo-managed skill, synchronize:

- `SKILL.md`
- `VERSION`
- `wuyong-skill-versions.md`
- `skill.capability.json`
- `registry/wuyong-skill-capabilities.json`

## Validation Commands

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities.py
python3 scripts/validate_skill_capabilities.py --schema
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_trigger_eval_selftest.py
python3 scripts/run_routing_consistency_selftest.py
python3 scripts/run_skill_capability_selftest.py
python3 scripts/audit_skill_cluster.py --include-v1-8
python3 scripts/run_all_checks.py --mode full --format json
python3 scripts/run_all_checks.py --mode full-install --format json
```

## Known Risks

- Trigger eval is deterministic coverage, not a real LLM routing quality evaluation.
- Direct activation is allowed only for the public task wizard and limited standalone helper cases.
- Cross-platform CI depends on GitHub-hosted runners and does not represent every local Codex environment.
- No-vendor governance depends on manual upkeep of upstream audit notes and external project registry metadata.

## Release Checklist

- capability metadata validates
- schema validation passes
- derived registry fresh
- trigger eval passes
- routing consistency passes
- CI matrix passes
- no-vendor registry complete
- no public seventh wizard menu

## Evidence

- branch:
- commit sha:
- CI run URL:
- validation command output summary:
