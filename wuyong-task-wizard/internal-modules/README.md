# Wuyong Task Wizard Internal Modules

This directory contains wizard-owned internal modules migrated from former repo-managed `wuyong-*` Skills.

Rules:

- Internal modules use `MODULE.md`, not `SKILL.md`.
- Internal modules are not Codex-discoverable and are not installed as standalone Skills.
- `wuyong-task-wizard` owns module routing and lazy loading.
- `registry.json` is the machine-readable module index.
- `legacy-invocation-map.json` maps old `$wuyong-*` names to internal module loading behavior.
- References, templates, scripts, assets, and selftests remain under each module and are loaded on demand.

Validation:

```bash
python3 scripts/validate_internal_modules.py
python3 scripts/build_internal_module_registry.py --check
python3 scripts/run_internal_module_routing_selftest.py
```
