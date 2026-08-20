# Archify Diagram Integration: Gap Analysis and Architecture Decision

Status: accepted architecture decision; Wave D3 production/export acceptance current
Analyzed repositories:

- `D:/workspace/mouse-skill` Wave D3 code baseline at
  `9b41e78d50bcf2389e93106e3302c5bdbc71949e`
- Wave D2 baseline `D:/workspace/mouse-skill` at `e0a08d6b9470c5a103a4d5a175936f7cbff05488`
- `D:/workspace/archify` Wave D3 code baseline at
  `3ae0c951b4e2ecfa77b10cd271abc69392d6a866`
- Archify package version `2.16.0`, JSON IR `schema_version: 1`, Node.js `>=18`

This document records the pre-implementation gap analysis required before changing the
diagram runtime. It is an ownership decision, not a copy of Archify schemas or receipt
schemas.

## 1. Historical baseline and current state

At the pre-refactor baseline, `wuyong-diagram-designer` was a complete but small diagram engine
rather than a facade. Its Python implementation owned an undocumented-in-schema `DiagramSpec 1.0`, a
15-kind allowlist, stable-ID patch operations, automatic/manual layout, orthogonal edge
routing, midpoint label placement, SVG generation, an HTML `<object>` viewer, Mermaid/DOT
export, and partial geometry/SVG validation.

The implementation and its documentation overstate several guarantees:

- most of the 15 accepted kinds have no type-specific rendering semantics;
- overlap, edge/node intersection, crossing, and overflow findings are usually warnings and
  therefore do not block `final_decision: pass`;
- the verification checklist names checks that the validator does not completely implement;
- there is no real visual-check, PNG adapter, Architecture Delta, or structured repair
  diagnostic contract;
- the on-disk legacy manifest omits its own manifest link because that entry is added only to
  the in-memory result after the file is written;
- legacy render failure can leave partial output, while Archify delivery is atomic.

At the refactor baseline, route-engine and module-loader components were individually lazy, but
there was no installed public Host/repository hook that connected `$wuyong-task-wizard` task text
to facade execution. The root route engine was not packaged with a copied Wizard install, the
loader only returned MODULE text, and no production caller invoked `diagram_capability.py`.
Therefore registry metadata and route selftests alone did not establish a public activation
chain. Wave D2 closed that gap with an installable deterministic route projection plus a small
registry-driven activation bridge; ordinary Direct Execution still loads no diagram material
and performs no Archify probe.

Archify is an independent, substantially more complete Diagram Engine. Its public package
provides five strict typed IRs, standalone schema validators, diagram-specific layout and
routing, self-contained HTML with inline SVG, composition checks, deterministic delivery,
receipt-bound unattended SVG/PNG export, visual-check evidence, interactive viewer exports, and
Architecture Delta. The engine is MIT
licensed and remains an external project; mouse-skill must not vendor, import, or reproduce
its implementation.

Wave D3 makes that facade boundary the current implementation: public Wizard activation reaches
the registry-owned adapter, process/receipt handling fails closed, deliver creates an exact
same-stem receipt bound to source/output identity, and Archify 2.16 public `export` publishes
receipt-bound SVG/PNG. Engine evidence remains separate from human review and task completion.

## 2. Responsibility matrix

| Capability | Current `wuyong-diagram-designer` | Archify 2.16.0 | Final owner |
| --- | --- | --- | --- |
| diagram intent routing | Wizard secondary route plus module metadata | `guide` can advise, but has no mouse task semantics | mouse-skill / Wizard |
| diagram type routing | 15-kind enum; no real backend dispatch | five explicit engine types | mouse facade selects; Archify executes its five types |
| semantic model | `DiagramSpec 1.0` | five strict Typed JSON IRs | Archify IR is canonical engine source; DiagramSpec is compatibility-only |
| stable ID | node/edge/panel IDs and SVG DOM IDs | required semantic node IDs; optional relationship IDs | Archify source IDs; mouse only orchestrates requested semantic patches |
| patch | 15 local DiagramSpec operations | no patch CLI; Typed Source is editable | mouse orchestration, followed by Archify validation/delivery |
| schema validation | ad-hoc Python checks, no JSON Schema | strict per-type schemas plus cross-reference checks | Archify |
| layout | local auto-layered/grid/manual heuristics | diagram-specific placement and layout checks | Archify |
| routing | local orthogonal midpoint routing and waypoints | diagram-specific ports/routes/corridors | Archify |
| SVG rendering | local renderer | canonical inline SVG rendering | Archify |
| HTML rendering | minimal external-object shell | self-contained interactive viewer | Archify |
| composition validation | partial and mostly warning-only | standard/showcase artifact checks and composition receipt | Archify |
| visual-check | absent | containment, screenshots, contact sheet, receipt | Archify; perceptual review remains separate |
| viewer | minimal HTML wrapper | interactive standalone viewer | Archify |
| export | requests and verifies public export receipts; does not render | public headless SVG/PNG plus viewer PNG/JPEG/WebP/SVG/WebM/share-card export | Archify renders; mouse verifies receipt/file identity |
| architecture delta | absent | `compare architecture` | Archify |
| diagnostics | string errors/warnings | structured engine diagnostics with supported fixes where available | Archify emits; mouse normalizes without cloning its schema |
| task verification | no diagram-specific integration | proves only diagram-engine facts | mouse Verification Gate |
| artifact provenance | local filename manifest and spec hash | delivery/visual/compare receipts and hashes | mouse integration; persistent manifest only in admitted Managed Workflow |
| policy and scope | capability declarations only | no mouse authorization semantics | Wizard Policy, Scope Lock, and Verification Gate |

## 3. Target boundary

```text
mouse-skill task intent / task truth
                 |
                 v
      wuyong-diagram-designer
      capability + facade + adapter
                 |
       stable process/JSON contract
                 |
                 v
       Archify independent engine
       IR / schema / layout / route
       render / viewer / visual check
                 |
                 v
       HTML + same-stem receipt + SVG/PNG + sidecars
```

The facade owns only diagram intent/type routing, request/result normalization, backend
selection, executable/version/capability probing, safe process invocation, receipt
normalization, deterministic fallback, compatibility, semantic patch orchestration, and
Policy/Scope/Verification/Provenance integration.

The facade does not own Archify IR definitions, validators, geometry, layout, relationship
routing, label placement, SVG/HTML rendering, viewer internals, visual quality rules, export
implementation, or Architecture Delta.

Archify does not own mouse task Acceptance, repository scope, business/code truth, completion
status, or persistence policy.

## 4. Stable mouse request/result contract

Mouse keeps a small envelope rather than a second universal Diagram IR.
The envelope is intentionally consumer-neutral so a future capability such as `mouse-image`
can call the same diagram boundary without copying Archify; this task does not modify
`mouse-image`.

`MouseSkill DiagramRequest v1` identifies:

- a request ID and operation (`validate`, `deliver`, `compare`, or `patch`); routing and an
  optional visual-check are deterministic parts of those operations rather than separate
  public request operations;
- the caller's mouse-skill diagram kind; the selected Archify type exists only in the result;
- an opaque source descriptor: `archify_typed_ir` or `legacy_diagram_spec_1_0` plus a path;
- optional output, repository root, `standard`/`showcase` Archify quality or the explicit
  `legacy_basic` compatibility profile, and visual-check requirement;
- no embedded renderer, geometry, or Archify schema knowledge.

`MouseSkill DiagramResult v1` separates:

- `routing`: classification, target type, selected backend, and deterministic reason;
- `backend`: availability, detected version/source, and required capabilities;
- `engine_evidence`: bounded command/exit/receipt records from Archify or the named legacy
  compatibility path;
- `artifacts`: path, media type, byte count, and SHA-256 facts exposed by the engine receipt;
- `diagnostics`: normalized code/message/subject/evidence/supported-fix projections;
- `task_verification`: always `not_evaluated` at adapter level. Only the
  Verification Gate may decide task completion.

The adapter preserves the raw Archify receipt as opaque engine evidence and validates only the
minimum command boundary needed to fail closed. It does not copy Archify's complete receipt
schema into mouse-skill.

Required availability and result codes are:

```text
AVAILABLE
UNAVAILABLE
VERSION_UNSUPPORTED
CAPABILITY_UNSUPPORTED
INVOCATION_FAILED
VALIDATION_FAILED
DELIVERY_FAILED
EXPORT_FAILED
VISUAL_CHECK_FAILED
SUCCESS
INVALID_REQUEST
COMPARISON_FAILED
PATCH_FAILED
LEGACY_FALLBACK_FAILED
```

An invalid JSON receipt, timeout, launch failure, command/receipt mismatch, schema-version
mismatch, or exit-code/`ok` contradiction is `INVOCATION_FAILED`. A valid Archify failure
receipt remains `VALIDATION_FAILED` or `DELIVERY_FAILED`; it must never trigger a silent legacy
retry. Visual-check exit 1 and exit 2 (skipped/Chrome unavailable after invocation) are both
`VISUAL_CHECK_FAILED`; neither is PASS or fallback-eligible.

## 5. Public Archify contract used by mouse-skill

The primary delivery path uses only public CLI commands:

```text
archify validate <type> <input.json> --quality showcase --json
archify deliver <type> <input.json> <output.html> --quality showcase --json
archify export <output.html> --svg <output.svg> --png <output.png> --json
archify visual-check <output.html> --json
```

The observed public render/advice/diagnostic surfaces are:

```text
archify render <type> <input.json> [output.html] [--quality standard|showcase] [--repo-root <path>]
archify guide [scenario or question] [--json] [--lang en|zh]
archify doctor
```

`render` is not used as an acceptance path, and `guide`/`doctor` are not diagram validity
evidence.

The additional receipt-bearing operation used for architecture delta is:

```text
archify compare architecture <base.json> <head.json> <output.html> --json
```

`render` is not an acceptance path because it has no JSON receipt and does not run the final
artifact checker. `deliver` is atomic and reports specification/artifact SHA-256 and byte
counts; its successful stdout is byte-identical to an exact same-stem receipt sidecar that binds
source and output identity. A showcase validate/deliver pass requires exit 0, a matching success
receipt, the type-specific artifact and composition checks, composition profile/status
`showcase/pass`, and zero composition errors and warnings. `export` binds the delivered HTML and
standalone SVG/PNG identities in a JSON receipt. `visual-check` binds its receipt and sidecars to
the delivered artifact but always reports perceptual `visualReview: pending`.

Because `visual-check` creates engine-owned sidecars beside the HTML, a required visual check
uses an isolated artifact directory. Source, baseline, patch, patched-source, CLI request, and
CLI result files must live outside that directory, so an engine sidecar cannot overwrite an
input or facade evidence file.

Executable resolution must be configurable and contain no development-machine path:

1. explicit executable supplied by the caller;
2. `ARCHIFY_BIN`;
3. the public launcher below an explicit `ARCHIFY_ROOT`;
4. `archify` on `PATH`.

The implementation invokes an argv array with `shell=False`, captures stdout/stderr/exit code,
uses a finite timeout, and forwards `TEMP`/`TMP` to an authorized D-drive directory on Windows.
A Windows npm `PATH` shim is never executed: the adapter may resolve only its adjacent public
`node_modules/archify/package.json` bin entry after package-root containment validation.

## 6. Type routing

Routing is deterministic and records semantic-loss classification.

| Input intent/kind | Class | Archify target | Default decision |
| --- | --- | --- | --- |
| architecture | A | architecture | Archify |
| component, deployment, topology/network topology, dependency graph | A | architecture | Archify for new Typed Source |
| workflow, flowchart, swimlane, approval flow, diagnostic flow, decision flow | A | workflow | Archify for new Typed Source |
| sequence, API interaction/request chain | A | sequence | Archify |
| data-flow/dataflow, pipeline, lineage | A | dataflow | Archify |
| state-machine, lifecycle | A | lifecycle | Archify |
| decision-tree | B | workflow candidate | explicit semantic-loss result; fallback only when explicitly eligible, otherwise unsupported |
| entity-relationship | B | architecture candidate | reject cardinality/key/attribute loss by default; explicit allow only |
| full ER modeling with cardinality/key/attribute fidelity | C | none | legacy fallback or capability unsupported |
| organization/org chart | C | none | legacy fallback or capability unsupported |
| infographic and other special business diagrams | C | none | legacy fallback or capability unsupported |

Class A means the intent naturally fits an Archify type; it does not mean an old DiagramSpec
can be losslessly translated. Class B requires an explicit migration choice because first-class
semantics are lost. Class C must never be disguised as one of Archify's five types.

## 7. DiagramSpec and stable-ID patch decision

`DiagramSpec 1.0` becomes deprecated, compatibility-only input. It is not the canonical model
for new diagrams and does not constrain Archify IR. Existing CLI entry points remain explicit
legacy fallback during this migration so unknown external callers do not break silently.

No automatic whole-document translator is accepted in this refactor. Legacy groups, lanes,
panels, footer, theme, geometry, ports, and diagram-kind semantics do not all have lossless
Archify equivalents. A future migration command must report every preserved, transformed, and
unmapped field rather than dropping data.

Stable-ID patch orchestration remains valuable. For Archify Typed Source it may locate an
explicit semantic ID, apply only the requested field changes, then call Archify validate and
deliver. Relationship patches require an authored relationship ID. The patcher does not
validate Archify schema or geometry itself. Legacy DiagramSpec patch behavior remains a named
compatibility path until consumers migrate.

## 8. Deterministic fallback

Legacy fallback is permitted only when:

- the requested diagram type is not supported by Archify;
- the executable is unavailable;
- an explicitly detected engine version or required capability is unsupported; or
- the input is an existing compatibility-only DiagramSpec that has no accepted lossless
  migration.

Fallback is allowed only if the selected legacy backend can consume the actual input format.
An Archify IR file cannot be handed to the legacy renderer. Invocation, validation, delivery,
or visual-check failures after Archify selection never switch engines silently.

Every fallback result records the triggering reason, source format, diagram kind, and selected
legacy entry. If neither backend can satisfy the request, the result is blocked rather than a
forged PASS.

The retained legacy CLI has only a named `legacy_basic` profile and cannot prove Archify
`standard`/`showcase` composition quality. Legacy fallback is eligible only when the request
explicitly selects `quality=legacy_basic`; a `standard`/`showcase` request is never silently
downgraded. The result records the compatibility warning and proves only `legacy_basic`, never
an Archify quality PASS.

## 9. Verification and provenance layering

Archify engine evidence proves only the facts named in its receipt: schema/render/artifact and
composition checks, artifact byte identity, visual containment/capture, or authored delta.
It does not prove that a diagram matches live infrastructure, repository behavior, business
truth, task scope, or user Acceptance.

The Verification Gate must bind Archify command evidence only to a diagram-artifact-validity
criterion. Business/code correctness requires separately mapped evidence. It must not rely on
the Gate's default behavior of binding an unmapped Acceptance to every command, because that
would let an Archify PASS semantically upgrade unrelated task claims.

Direct Execution keeps receipts as ephemeral command evidence and creates no `codex_context`,
`codex_artifact`, or Artifact Provenance manifest. In an admitted Managed Workflow, the mouse
integration may register the raw receipt and delivered files in the existing Artifact
Provenance manifest using real path/size/SHA facts. Artifact Provenance remains an integrity
owner, not completion authority.

## 10. Context, platform, installation, and license

- The module remains `INTERNAL_ONLY` and lazy. A non-diagram route does not probe Archify, read
  its schemas, read this integration document, or load Artifact Provenance.
- Archify remains independently installed and versioned. mouse-skill does not copy its source,
  schemas, renderer, viewer, tests, or package dependencies.
- Native Windows and POSIX execution are supported. WSL is never used. On Windows, `TEMP`,
  `TMP`, Python cache, Node/browser profile, E2E outputs, and sidecars must stay under authorized
  D-drive roots for this repository policy.
- `--repo-root` is forwarded only for Archify architecture repository-evidence requests.
- External engine: `tt-a1i/archify`; license: MIT. CLI-only use copies no Archify code, so no
  source notice is introduced into mouse-skill artifacts.

## 11. ARCHIFY_GAP

### ARCHIFY_GAP-1: no machine-readable version/capability endpoint

Archify 2.15.0 had no `--version`, `version --json`, `doctor --json`, or
`capabilities --json`. `doctor --json` currently ignores the flag and emits human text.
Therefore a PATH-only installation cannot provide a stable machine-readable version contract.

Current fail-closed workaround:

- use public package metadata only when an explicit install root/resolved distribution exposes
  it;
- use `doctor` exit code plus the public help surface for required command/type probing;
- reject unknown or unsupported version/capability when the operation requires that guarantee.

Recommended upstream public addition: `archify doctor --json` returning engine version, CLI
contract version, IR schema versions, supported types, commands, and capabilities. This gap does
not require modifying the Archify repository for the explicit-root E2E in this task.

### Resolved ARCHIFY_GAP-2: headless export CLI

Archify 2.15 supported interactive viewer exports but had no public `archify export` command.
Archify 2.16 resolves the integration gap with receipt-bearing unattended SVG/PNG export. The
mouse facade validates the public receipt, input HTML identity, output signatures, byte counts
and SHA-256; it does not copy or reimplement the exporter.

### ARCHIFY_GAP-3: visual-check diagnostics differ from validate/deliver

`visual-check` has structured status/error/capture data but not the same
`diagnostics[].supportedFixes` contract. mouse-skill may normalize its failure message but must
not attribute invented supported fixes to Archify.

## 12. Migration and Wave D3 verification

The initial refactor completed the request/result schemas, thin subprocess adapter, fake-engine
failure matrix, primary Archify backend, explicit DiagramSpec compatibility boundary, semantic
patch orchestration, registry/maps projection, and a two-case architecture/workflow development
E2E. That run is historical evidence for the adapter refactor, not proof that the public Wizard
could activate the facade or that all supported operations were exercised.

Wave D2 historically closed the remaining activation and first acceptance surface:

1. the public Wizard packages the existing deterministic route logic and uses a small,
   registry-driven activation bridge;
2. the public instruction → route → optional module → registry → facade → fake Archify →
   schema-valid DiagramResult chain is executable, with negative requests proving zero probe;
3. the opt-in real runner covered five deliver/visual-check cases, architecture compare, and
   stable-ID patch followed by validate/deliver/visual-check;
4. the runner recomputes every input/output/receipt/screenshot/contact-sheet identity, proves zero
   source mutation and zero Archify repository change, and keeps task verification not evaluated;
5. an external visual review bundle recorded automated/model findings without impersonating human
   review; and
6. targeted, protected quick, and protected full results are compared to the recorded `e0a08d6`
   baseline with no new task-related failure accepted.

Wave D3 is the current production/export acceptance:

1. delivery is transactional across the HTML and its exact same-stem receipt; the runner proves
   that receipt raw bytes equal stdout and that the receipt binds source/output identity;
2. Archify 2.16 public `export` publishes receipt-bound standalone SVG/PNG for all five deliver
   types and the stable-ID patched architecture;
3. six visual cases pass containment/capture plus ten deterministic objectives with zero
   diagnostics; automated evidence does not impersonate human review;
4. the fresh `wave-d3-medium-final-20260820-06` run passes all seven cases and inventories all 63
   normalized artifacts while proving the Archify HEAD/porcelain identity did not change; and
5. a repository review bundle projects five SVG/PNG pairs with a manifest bound to the raw
   evidence identity, semantic inventory, objective IDs, bytes and SHA-256.

Required regression groups are adapter availability/failure/success, type routing A/B/C,
no-import/no-copy/no-hardcoded-development-path boundaries, DiagramSpec compatibility, stable-ID
patch behavior, Archify engine PASS versus task PASS separation, registry/codegen consistency,
and context-lazy routing.

The historical two-case run and Wave D2 evidence are preserved rather than promoted as current.
The accepted Wave D3 seven-case result with bound delivery/export/visual artifacts is recorded in
[Archify Diagram Integration E2E Evidence](./archify-diagram-e2e-evidence.md). Automated visual
objectives and authority boundaries are recorded in
[Archify Diagram Visual Acceptance](./archify-diagram-visual-acceptance.md), and the five-type
SVG/PNG projection is under [`wave-d3-diagram-review/`](./wave-d3-diagram-review/README.md).
Human review remains `not_performed`, visual review remains `pending`, task verification remains
`not_evaluated`, and behavior delta remains `not_measured`.
