# Wuyong Skill Cluster V7.1 Release Notes

## Scope

V7.1 targets the `release/V7.1` branch. It adds the internal business knowledge management route and hardens release hygiene, registry coverage, Windows/macOS validation, healthcheck semantics, CI frontend coverage and path boundary checks.

Public task execution entry remains only `wuyong-task-wizard`.

## New Skill

`wuyong-business-knowledge-manager` is added as a repo-managed internal route skill at version `0.1`.

It governs business knowledge base source registry, claim-source mapping, ontology, knowledge graph construction, graph validation, verification gaps, external public-source boundaries, evidence translation and document generation rules. It defaults to proposal-first and does not add a task-wizard menu item.

## No-Vendor Boundary

Understand-Anything is an external reference only. V7.1 may record no-vendor adoption notes and generic graph-management ideas, but must not install, call, copy, vendor, wrap or treat Understand-Anything as a source-of-truth runtime.

Do not copy Understand-Anything source, prompts, plugin metadata, dashboard code, installers, templates or long-form content into this repository.

## V7.0 To V7.1 Compatibility

V7.1 keeps the V7.0 public entry model, six-item task-wizard menu, proposal-first knowledge policy and release hygiene checks.

The `-s` / `--supervisor` flags remain parse-compatible only. In V7.1 they must report `blocked-control-plane-removed`, must not emit broker console commands, must not launch workers and must fall back to ordinary slice-first task-wizard routes when multi-process collaboration is unavailable.

Frontend build validation now covers `ubuntu-latest`, `windows-latest` and `macos-latest` in CI.

## Source Of Truth

- Skill registration: `wuyong-skill-versions.md`
- Skill version: `wuyong-business-knowledge-manager/VERSION`
- Per-skill capability metadata: `wuyong-task-wizard/internal-modules/wuyong-business-knowledge-manager/module.capability.json`
- Generated capability registry: `registry/wuyong-skill-capabilities.json`
- Public navigation: `README.md`
- Cluster architecture: `WUYONG_SKILL_CLUSTER.md`
- Inventory and route map: `skill-map.md`

## Migration And Compatibility

1. Confirm the active branch is `release/V7.1`.
2. Confirm `wuyong-business-knowledge-manager/VERSION` is `0.1`.
3. Confirm `wuyong-skill-versions.md` contains `wuyong-business-knowledge-manager` with matching `name`, `version`, `path` and description.
4. Confirm README, cluster docs and skill-map describe the skill as an internal route skill.
5. Confirm no Understand-Anything source or installer content was vendored.
6. Run the validation commands below and record results as evidence.

## Validation Commands

Windows PowerShell:

```powershell
py -3 scripts\wuyong_skill_versions.py verify
py -3 scripts\validate_skills.py
py -3 scripts\validate_skill_capabilities.py
py -3 scripts\build_skill_capability_registry.py --check
py -3 scripts\run_windows_platform_boundary_selftest.py
py -3 scripts\run_path_boundary_selftest.py
py -3 scripts\run_install_scope_windows_selftest.py
py -3 scripts\run_codexmgr_start_scripts_selftest.py
py -3 wuyong-business-knowledge-manager\scripts\business_kb_validate.py --kb-root wuyong-business-knowledge-manager\selftests\fixtures\minimal-business-kb --format json
powershell -ExecutionPolicy Bypass -File wuyong-business-knowledge-manager\selftests\run-selftest.ps1
py -3 scripts\run_all_checks.py --mode quick --format json --summary-only

Push-Location codexmgr\frontend
npm ci
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
Pop-Location
```

macOS / Linux:

```bash
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skills.py
python3 scripts/validate_skill_capabilities.py
python3 scripts/build_skill_capability_registry.py --check
python3 scripts/run_path_boundary_selftest.py
python3 wuyong-business-knowledge-manager/scripts/business_kb_validate.py --kb-root wuyong-business-knowledge-manager/selftests/fixtures/minimal-business-kb --format json
bash wuyong-business-knowledge-manager/selftests/run-selftest.sh
python3 scripts/run_all_checks.py --mode quick --format json --summary-only
cd codexmgr/frontend && npm ci && npm run build
```

## Known Risks

- Windows-only selftests may report `SKIP` on non-Windows hosts; healthcheck summaries must count those as skipped, not passed.
- Symlink or junction escape coverage depends on local permission to create links. If link creation is unavailable, record the skip explicitly.
- Frontend validation depends on local Node and npm availability.
- Full and full-install healthchecks can be slower than quick checks and may expose environment blockers unrelated to V7.1 source changes.

## Release Checklist

- [ ] Current branch is `release/V7.1`.
- [ ] `wuyong-business-knowledge-manager` is registered in `wuyong-skill-versions.md`.
- [ ] `wuyong-business-knowledge-manager/VERSION` is `0.1`.
- [ ] README contains `RELEASE_NOTES_V7.1.md` and `wuyong-business-knowledge-manager/`.
- [ ] `WUYONG_SKILL_CLUSTER.md` states the only public entry remains `wuyong-task-wizard`.
- [ ] `skill-map.md` lists 33 repo-managed skills and includes `wuyong-business-knowledge-manager`.
- [ ] No Understand-Anything source, installers, dashboard, prompt text or plugin metadata is vendored.
- [ ] Windows frontend gate uses `Push-Location` and `$LASTEXITCODE` short-circuiting.
- [ ] CI frontend build covers `ubuntu-latest`, `windows-latest` and `macos-latest`.
- [ ] Validation commands above are run and recorded.

## Evidence Template

Record each command, status, host OS and notes. Do not mark skipped, blocked or unverified commands as pass.

Windows frontend release gate evidence should use this command block:

```powershell
Push-Location codexmgr\frontend
npm ci
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
Pop-Location
```

Evidence table:

| Command | Status | Host | Notes |
| --- | --- | --- | --- |
| `py -3 scripts\wuyong_skill_versions.py verify` |  | Windows PowerShell |  |
| `py -3 scripts\validate_skill_capabilities.py` |  | Windows PowerShell |  |
| `py -3 scripts\build_skill_capability_registry.py --check` |  | Windows PowerShell |  |
| `py -3 scripts\run_windows_platform_boundary_selftest.py` |  | Windows PowerShell |  |
| `py -3 scripts\run_path_boundary_selftest.py` |  | Windows PowerShell |  |
| `py -3 scripts\run_all_checks.py --mode quick --format json --summary-only` |  | Windows PowerShell |  |
| Windows frontend release gate command block above |  | Windows PowerShell |  |
| `python3 scripts/wuyong_skill_versions.py verify` |  | macOS / Linux |  |
| `python3 scripts/run_all_checks.py --mode quick --format json --summary-only` |  | macOS / Linux |  |
| `cd codexmgr/frontend && npm ci && npm run build` |  | macOS / Linux |  |

## Residual Risk

Record any skipped platform-specific checks, missing local dependencies, slow full healthchecks, or environment-only failures here before publishing V7.1.
