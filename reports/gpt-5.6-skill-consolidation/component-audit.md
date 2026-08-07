# GPT-5.6 Skill Consolidation Component Audit

> Implementation input. Audited against `main` at `f20f6a10fc7b482d4b2b6483773b354ce33b6227`; current-worktree traceability facts were re-audited at `2026-08-06T19:32:59Z`. The machine-readable source is [`component-audit.json`](./component-audit.json).

The JSON contains 78 audited components: 24 `delete`, 27 `merge`, 18 `retain` and 9 `retain_as_script_only`. Every component has the required fields `component`, `type`, `current_purpose`, `model_native_reasoning_only`, `has_deterministic_script`, `has_persistence_value`, `has_security_value`, `has_external_adapter_value`, `referenced_by`, `tests`, `install_or_registry_impact`, `decision`, `target_component` and `reason`. Its `decision` values are restricted to `delete|merge|retain|retain_as_script_only`; the shorter tables below add human-readable merge/shrink modifiers without changing that canonical decision. The audited `type` set covers `public_skill|internal_module|runtime|script|schema|template`.

## Decision rule

Delete model-native planning, decomposition, review, summarization and routing methodology when it has no unique deterministic code, persistent state, security boundary, external adapter or stable data model. Merge duplicate lifecycle owners. Retain deterministic Git scope, policy, verification, persistence, recovery, provenance, platform adapters, governed maps, schemas, validators and renderers.

`has_external_adapter_value` means that audited production code before or after consolidation directly invokes an external executable, service, API, browser, Git or OS/platform adapter. Same-repository Python delegation that adds no adapter semantics, metadata governance, action classification, host-receipt consumption and selftest-only subprocesses do not count as external adapters.

Audit boundary: this report does not claim repository-wide zero Habit text or state. The explicit `codexmgr/` `no_touch` tree still contains complete Habit-named UI, API and database surfaces. The explicit `output/` and `upstream-audits/` no-touch trees also retain one isolated superseded loop-facade documentation island with no active Registry, installer, loader, capability, version-source or current-document projection link. Likewise, host-only `AuthorizationContext` blocks caller-supplied authorization but still trusts host-process injection; external cryptographic host/user-intent attestation is not an implemented guarantee. Workflow `runtime_agent_id|spawn_call_id` fields are identity references only: the runtime validates their structure, immutability and result binding but does not authenticate caller provenance or treat them as Host attestation.

## Audited baseline and target

| Surface | Before | Target | Rationale |
| --- | ---: | ---: | --- |
| Discoverable skills | 8 | 5 | Keep Wizard/Resume plus three independently discoverable deterministic domain runtimes; users are still directed to Wizard. |
| Registered internal modules | 30 | 8 | Register only lazy route capabilities; deterministic libraries become unregistered packages. |
| Ordinary Direct route | many default modules | 0 runtime modules | Scope Lock and necessary Verification are deterministic runtime calls, not routed methodology modules. |

The target keeps `wuyong-code-map`, `wuyong-business-map` and `wuyong-workflow-runtime` discoverable because current Codex discovery uses each `SKILL.md` description to trigger these specialized deterministic capabilities reliably when Wizard context is not already loaded. This is not a user menu: documentation and normal invocation remain Wizard-first, and ordinary tasks do not load these skills.

## Public skills

| component | current purpose | native-only | deterministic / persistent / security / adapter value | referenced by / tests | decision | target | reason |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `wuyong-task-wizard` | Public lifecycle and duplicated engineering methodology | partial | scope/policy/verification integration | README, installers, Wizard/routing tests | retain + shrink | same | Keep exactly six responsibilities; delete how-to-work prose. |
| `wuyong-task-resume` | Canonical snapshot restore alias | no | secure snapshot, CAS and cross-session state; delegates platform storage to Task Context and owns no adapter | Task Context, resume/platform tests | retain | same | Persistent state and platform security are not model-native. |
| `wuyong-habit-ultra` | Parallel preference facade | yes | none | public registry, installer, habit tests | delete | centralized legacy map | Normalize only to `parallelize_only_independent_work: true`. |
| `wuyong-loop-task` | Bounded-loop facade | mostly | unique negative validation cases only | registry, installer, loop/runtime tests | merge | Workflow Runtime | Migrate tests, not a second lifecycle. |
| `wuyong-code-map` | Recomputable graph, frontend evidence closure and impact map | no | scripts, schemas, persistence, Git adapter | Wizard/Task Init/Diagram, 12 frontend validator checks | retain lazy | same | Independent deterministic domain trigger. |
| `wuyong-business-map` | Source registry, canonical claim lint, frontend semantics and ontology | no | persistent governed external-source data; no network adapter | Wizard/Task Init/maps, 30 consolidated checks | retain lazy | same | Owns durable business/source truth. |
| `wuyong-workflow-runtime` | Managed persistence/recovery/concurrency | no | CAS, leases, recovery, adapters | Wizard/Resume/Context, runtime tests | retain + shrink | same | Keep only real Managed Workflow runtime. |
| `wuyong-workflow-runtime/scripts/autonomous_dispatcher.py` | Duplicate initialize/attempt/result/reconciliation/Verification CLI lifecycle | no | Loop/workflow suites retain HMAC, budgets, state seal and Host runner bindings; Verification adds 1 positive route/Review integration, 6 full-contract route-binding tamper rejections and 5 invalid-contract rejections | no production caller; stale dispatcher test/manifest only | merge | Workflow Runtime | Delete the second facade; keep `workflow_orchestrator.py` as runner and `autonomous_loop.py` as bounded-recovery state machine. |
| `wuyong-check-version` | External Git relation check | no | deterministic version comparison and network adapter | registry/install/version tests | script only | `wuyong-skill-maintenance` | Wizard can route the intent; comparison code remains. |

## Registered internal modules

| component | current purpose | native-only | deterministic / persistent / security / adapter value | decision | target and retained value |
| --- | --- | --- | --- | --- | --- |
| `wuyong-chrome-access` | Authorized login-state browser adapter | no | security + host adapter | retain | Credential-sensitive action and download boundaries. |
| `wuyong-diagram-designer` | Diagram design plus renderer/patcher | partial | renderer, validator, patcher | retain | Remove no required deterministic assets. |
| `wuyong-skill-auditor` | Skill maintenance narration | mostly | no unique code today | merge | `wuyong-skill-maintenance`; add retained version checker. |
| `wuyong-ci-adapter` | CI discovery/report prose | yes | none in module | merge | Verification Gate; use canonical test-evidence code. |
| `wuyong-codereview` | Reviewer prose, diff/scope scripts and a legacy Codex/GH/Git launcher | partial | diff fingerprint, Acceptance mapping and partial unsafe external-adapter value | merge | Verification Gate keeps deterministic validation; unsafe launcher is retired; reviewer execution and receipt authentication are supplied through a host-provided `HostReviewVerifier`. |
| `wuyong-operation-guardrails` | Duplicate policy prose | yes | none | merge | Policy Enforcer canonical engine/schema. |
| `wuyong-policy-enforcer` | High-risk operation decisions | no | deterministic security decisions | retain + merge | One `allow|block|needs_user_decision` owner. |
| `wuyong-verification-gate` | Completion decision from real command/oracle, scope, Acceptance, Host-only route admission and 13-class fixed-diff review provenance | no | deterministic validation + Host-registry security boundary | retain + merge | One registered completion authority; serialized input cannot mint or downgrade route/review authority and CI/review facades are removed. |
| `wuyong-artifact-provenance` | Canonical-root artifact/context routing, anchored reads, manifest/claim digest closure, secret scan and governed proposals | no | persistence + integrity + security | retain + merge | One lazy owner; 19 checks cover closure, restricted fail-closed and material knowledge proposals. |
| `wuyong-skill-maintenance` | Version/capability consistency and external Git relationship audit | no | deterministic comparison + external adapter | retain + merge | Keep one lazy maintenance owner; version facade becomes a script. |
| `wuyong-runtime-foundation` | Runtime primitives | no | persistence/security/host adapter | script only | `internal-runtime/foundation`; no route or Module narrative. |
| `wuyong-runtime-execution` | Bounded command/process/API adapter | no | timeout/redaction/identity/unknown outcome | script only | `internal-runtime/execution-adapter`. |
| `wuyong-task-playdown` | Supervisor, worker bus, duplicate state | mostly | weaker duplicate persistence and Git/exclude adapter | merge | Workflow/Foundation retain canonical Git/runtime controls; delete second lifecycle. |
| `wuyong-task-wizard/supervisor` | Legacy daemon/scheduler/profile/worker-bus lifecycle, task-number queue, session renewal and CLI | partial | duplicated persistence/security/adapters with no production caller | delete | Remove the second lifecycle and its orphan queue/session/delegation runners; canonical Workflow Runtime, Task Context, Policy and Verification retain the real capabilities. |
| `wuyong-slice-contract` | Generic slicing method | yes | none | merge | Runtime validates dependencies/paths/acceptance/ownership/budget. |
| `wuyong-habit` | Planning/delegation profile coupled to root concurrency, evidence, reattach and runtime-registration scripts | partial | deterministic path/evidence gates plus codexmgr SQLite adapter | delete | Audit scripts individually; keep five short host rules and canonical Workflow identity/path-conflict behavior. |
| `wuyong-habit-full` | Profile alias | yes | none | delete | Legacy normalization only. |
| `wuyong-habit-lite` | Profile alias | yes | none | delete | Legacy normalization only. |
| `wuyong-hmex-intake` | Generic instruction intake | yes | none, no external consumer found | delete | Wizard Instruction Analysis. |
| `wuyong-interface-designer` | Generic interface design | yes | no unique validator | delete | Native execution. |
| `wuyong-testcase-normalizer` | Generic testcase organization | yes | no external schema | delete | Native execution. |
| `wuyong-vertical-slice-planner` | Generic task slicing | yes | none | delete | Native execution plus runtime field validation. |
| `wuyong-environment-doctor` | Generic environment diagnosis | yes | no unique probe | delete | Native project commands through Verification. |
| `wuyong-context-budgeter` | Loading profiles and resume plan | mostly | minimal plan/schema | merge | Task Context; link-only, on-demand resume bootstrap. |
| `wuyong-correction-memory` | Universal reflection/failure recall | mostly | proposal writer/dedup | merge + downgrade | Artifact Provenance, explicit/stable correction only. |
| `wuyong-evidence-guardian` | Evidence prose and compression gate | partial | compression/integrity | merge | Artifact Provenance; never auto-load Direct. |
| `wuyong-runtime-trace` | Trace and claim-evidence validation | no | schema, redaction, integrity | merge | Artifact Provenance. |
| `wuyong-closeout-sync` | Generic closeout/sync templates plus context, communication and token gates | partial | deterministic metadata persistence and output validators | merge | Audit helpers individually; Artifact Provenance/Task Context retain only material manifests, links and proposals. |
| `wuyong-knowledge-router` | Destination selection prose | yes | none | merge | One canonical Artifact/Context/Knowledge boundary. |
| `wuyong-knowledge-distiller` | Summarization/promotion method | yes | none unique | merge | Proposal schema and provenance classification only. |
| `wuyong-external-reference-intake` | External source adoption | partial | stable source model; fixture-only intake without network access | merge | Business Map source/adoption governance. |
| `wuyong-frontend-business-map` | Source and business UI mapping | partial | stable records/fixtures | split + merge | Source topology to Code Map; semantics/click paths to Business Map. |
| `wuyong-task-context` | Canonical snapshot/lease/resume | no | persistence, CAS, POSIX/Windows security | retain + merge | Absorb only minimal Context Budgeter behavior. |
| `wuyong-task-init` | Explicit project initialization | no | deterministic project probe/profile/managed AGENTS merge plus Git/provider adapters | retain | Never load for ordinary tasks. |

## Non-Module assets

| component | type | decision | reason |
| --- | --- | --- | --- |
| Scope Lock | runtime | retain | Git `-z` state, Dirty Patch, no-touch, rename, ignored files, receipts and task diff must fail closed; exact-target proof bounds late authorization while final audit stays full-repository. |
| Verification Gate runtime | runtime | retain + consolidate | Real commands, exit/output/oracle status, scope/Acceptance mapping and Host-verified independent high-risk review determine completion. |
| Decision Gate | runtime | retain lazy | Repository/task-bound receipts, Git identity normalization and interaction limits cannot trust caller counters. |
| Task Context platform storage | script/schema | retain | POSIX and Windows secure snapshot, CAS and atomic replace are canonical persistence. |
| `internal-runtime/foundation` | runtime | retain as script only | Spawn identity, cache, trusted runner, runtime storage and deployed-copy checks remain unregistered deterministic primitives. |
| `internal-runtime/execution-adapter` | runtime | retain as script only | argv boundaries, timeout, truncation, redaction, process identity and unknown outcome remain without a routed Module. |
| `internal-runtime/test-evidence` | script | retain as script only | Test command, exit/output completeness, oracle and source/test records remain behind Verification Gate. |
| `internal-runtime/verification` | runtime | retain as script only | Fixed task diff, Changed File/Acceptance mapping, Scope receipt and completion status remain canonical code. |
| `scripts/command_guard_engine.py` | script | merge, then delete facade | Destructive shell/Git/publish checks move to Policy Enforcer; obsolete Habit, Closeout and duplicate resume/publish gates and their selftest are deleted. |
| `scripts/communication_artifact_gate.py` | script | merge | Deterministic claim/evidence and residual-risk shape validation moves under Artifact Provenance; the universal communication/closeout gate is deleted. |
| `scripts/context_intelligence_runtime.py` | runtime | merge | Shared-memory initialization and all-phase load/closeout logic are real persistence, but Direct Execution must remain zero-persistence; retain only link-based resume and material provenance behavior. |
| `wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/shared_memory_tool.py` | script | merge, then delete legacy pool | Deterministic dedupe and raw-evidence separation were real, but HOT/WARM/COLD JSONL state is a second context lifecycle with no production consumer; Task Context retains canonical snapshot/resume links and Artifact Provenance retains manifest/claim/source integrity. |
| `scripts/habit_closeout_contract.py` | script | delete | Deterministic parser validates retired Habit phases and mandatory token-estimate prose, not completion evidence or an external contract. |
| `scripts/habit_concurrency.py` | script | merge | Preserve deterministic independent-path/conflict rules in Wizard/Workflow; delete profile resolution, pool sizing and refill methodology. |
| `scripts/habit_full_load_gate.py` | script | delete | Inert deprecated Full Load compatibility shim has no enforcement beyond the retired profile. |
| `scripts/habit_gate.py` | script | merge | Worker identity, ownership and evidence checks move to Workflow/Verification; delete the Habit process/profile lifecycle wrapper. |
| `scripts/habit_runtime_registry.py` | script | delete | Real codexmgr SQLite adapter has no production caller and persists retired Habit profile state outside canonical Workflow/Task Context state. |
| `scripts/habit_subagent_reattach_gate.py` | script | merge | Reattach safety moves to canonical Workflow resume, lease, worker identity and result reconciliation; delete the Habit-specific second gate. |
| `scripts/render_prompt_pack.py` | script | delete | Deterministic renderer has no remaining input or consumer after prompt packs and profiles are retired. |
| `scripts/session_renewal_gate.py` | script | merge | Secure resume and decision receipts remain in Task Context/Decision Gate; task-number/phase renewal is a duplicate lifecycle. |
| `scripts/sync_codex_prompts.py` | script | delete | Delete the entire `docs/slash-commands/` source surface, installer and self-test: its pickup/handoff/review/audit facades duplicate canonical Wizard, Resume, Verification, Task Context and Skill Maintenance lifecycles. |
| `scripts/token_savings_closeout_gate.py` | script | delete | Approximate mandatory token accounting is deterministic but is neither completion evidence nor durable project knowledge. |
| `scripts/validate_profile.py` | script | delete | Secret-aware validator only serves the deleted prompt-profile format; general credential policy remains canonical. |
| `scripts/wizard_task_queue.py` | runtime | delete | Persistent localhost queue/editor is a second task lifecycle; Managed Workflow work-unit/lease state is the sole retained queue-like state. |
| `scripts/wuyong_task_wizard.py` | script | delete | Thin wrapper cannot operate without the deleted Supervisor CLI and owns no independent capability. |
| `scripts/habit_agent_cleanup_gate.py` | script | retain as script only | The no-touch CodexMgr runtime imports `STATUS_VALUES`; retain only that four-value persisted completion-safety vocabulary, keep the Habit evaluator/CLI/route deleted, and do not create a redundant source mirror. |
| `scripts/migrations/20260429-bootstrap-wuyong-habit-modes.py` | script | delete | Uncalled one-shot generator would restore retired Habit Skills, public Registry entries, directory-scanning installers and obsolete current documentation; Git history retains traceability. |
| `scripts/migrations/20260429-patch-wuyong-habit-agent-counts.py` | script | delete | Uncalled fixed-agent-count patcher targets only retired lite/full files and would restore profile methodology; its legacy prerequisites are absent. |
| Registry and capability consistency tooling | script | retain as script only | Version, component count, paths, hashes and generated projections require reproducible parsers/builders, but the tooling is not a routed Module. |
| Evidence/trace/claim schemas | schema | merge | One Artifact Provenance owner prevents storage and provenance drift. |
| Frontend map schemas/fixtures | schema | split + merge | Preserve existing mapping ability without a separate facade. |
| Evidence/knowledge templates | template | retain canonical only | Keep stable manifest/proposal fields; delete duplicate closeout formats. |
| `prompt-packs/` + `templates/agent-friendly-project/` + orphan `selftests/task-wizard/` | template | delete | Duplicated role prompts, route narratives and generic scaffold are model-native; the template itself is not an adapter, while its renderer and external prompt-sync adapter are audited separately before deletion. |
| `profiles/` | template | delete | Fixed prompt cohorts duplicate native scheduling and centralized legacy normalization; their deterministic validator is audited separately before deletion. |
| `someprompt/disabletui.md` | template | delete | Orphan operations prompt with no caller or deterministic implementation; it forced explicit `wuyong-habit`, phase narration and a fixed generic execution recipe. |

The 78 JSON records are component-level decisions and include 17 audited root-level `scripts/*.py` component records individually: 9 canonical `delete`, 7 canonical `merge` and 1 `retain_as_script_only`; 16 of those root scripts are physically removed. The two deleted `scripts/migrations/*.py` components, nested legacy Workflow dispatcher facade and nested legacy Task Context shared-memory helper are separate records. Source mirrors, dedicated self-test runners, fixtures, scaffolds and projection files remain supporting-file effects rather than additional components; the final report lists those physical paths separately so component counts and file traceability are not conflated.

## Deterministic boundaries that must survive implementation

- Scope: real Git diff, Dirty Patch preservation, expected paths/roots, `no_touch`, rename/ignored handling, waiver and same-session receipt.
- Policy: one deterministic `allow|block|needs_user_decision` engine covering path, shell, Git, browser, knowledge/context writes, credentials, production, irreversible actions, publish and external cost.
- Verification: real command/output/exit/oracle evidence, truncation failure, Acceptance/Changed File/source-test mapping, high-risk independent-review policy and host-verifier registry/binding/context validation (receipt authentication and review execution are host-supplied; no production default verifier), and non-pass waiver semantics.
- Workflow: admission-before-state, project-local persistence, CAS, leases, failure fingerprints, bounded recovery (`10/3/2`), path ownership, worker identity, unknown-outcome reconciliation and artifact links.
- Context: minimal resume bootstrap; POSIX and Windows secure snapshots; symlink/reparse rejection; CAS and atomic replace.
- Provenance/maps/adapters: artifact integrity and redaction, claim/source links, governed knowledge proposals, deterministic code/business maps, Chrome adapter, version comparison, diagram renderer/validator/patcher.

## Windows drift found and resolved

The baseline audit found that Task Context already implemented Windows secure snapshot storage with verified parent handles, reparse rejection, named mutex protection and handle-based atomic replace while Resume's active documentation and metadata still claimed Windows was always unsupported. The implementation now aligns Resume/Wizard/Cluster documentation, capability metadata and platform tests with the POSIX and Windows adapters. Executed Windows snapshot, junction/reparse, CAS and atomic-replace fixtures pass; genuinely unavailable cross-platform probes remain explicit SKIP rather than PASS.
