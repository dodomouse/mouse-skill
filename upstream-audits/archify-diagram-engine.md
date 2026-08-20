# Upstream Audit: Archify Diagram Engine

## Audit Metadata

- Audit date: 2026-08-19
- Source repository: <https://github.com/tt-a1i/archify>
- Upstream commit reviewed: `82e63c9ec3cc169b87d2829faae061f3dac8dba1`
- Package version reviewed: `2.15.0`
- Typed IR schema version: `1`
- License: MIT
- Local decision: public-CLI integration, no source vendor, no internal imports

## Files Reviewed

- `README.md`
- `DESIGN.md`
- `PRODUCT.md`
- `archify/SKILL.md`
- `archify/package.json`
- `archify/bin/archify.mjs`
- `archify/schemas/`
- renderer-facing README and shared CLI/diagnostic contracts under `archify/renderers/`
- `archify/references/authoring-contract.md`
- `archify/references/delivery-contract.md`
- `archify/references/viewer-runtime.md`
- Architecture Delta and visual-check receipt implementations needed to verify their public command results

Renderer geometry, layout, validator implementation, viewer internals, generated validators, and generated brand data were not adopted as Mouse Skill contracts.

## Public Contract Findings

Archify exposes five strict typed JSON IR modes:

```text
architecture
workflow
sequence
dataflow
lifecycle
```

Each mode requires `schema_version: 1`, `diagram_type`, `meta.title`, and its mode-specific semantic collections. Unknown fields fail schema validation. Semantic node IDs are required; relationship IDs are optional in ordinary rendering but Architecture Delta requires stable connection IDs.

The integration-grade command path is:

```text
archify validate <type> <input.json> --quality showcase --json
archify deliver <type> <input.json> <output.html> --quality showcase --json
archify visual-check <output.html> --json
```

Validate and deliver return schema-versioned JSON receipts. Failure receipts contain `stage`, `error`, and structured diagnostics with `code`, `severity`, `message`, `subject`, `evidence`, and `supportedFixes`. Delivery freezes the exact specification bytes, uses a same-directory candidate, runs the final artifact checker, atomically commits the HTML, and returns specification and artifact SHA-256/byte counts.

Showcase acceptance requires all nine artifact checks, composition status `pass`, zero errors, and zero warnings. Exit code and receipt must agree; invalid JSON or an inconsistent receipt fails closed.

Visual-check binds its evidence to the delivered artifact SHA-256, checks containment at 1440x900, 1600x1000, 1920x1080, and 2048x1320, and captures light/dark evidence at the smallest and largest sizes. Exit `0` is automated pass, `1` is failure, and `2` is skipped because Chrome/Chromium is unavailable. Its `visualReview` remains `pending`.

Architecture compare validates both sources and produces a complete stable-ID delta receipt plus HTML. It explicitly does not infer runtime impact, causality, risk, or mergeability.

## Installation And Discovery Findings

The package requires Node.js 18 or newer. The reviewed development checkout passed `doctor` with Node.js 24.12.0, but no `archify` executable was registered on PATH. Current development integration therefore requires an explicit executable or root configuration; no formal implementation may hard-code the checkout used for this audit.

Archify itself does not interpret `ARCHIFY_BIN` or `ARCHIFY_ROOT`; those are Mouse Skill adapter settings used to resolve the public CLI. Engine flags such as `--quality` and `--repo-root` should be passed on the command line. Repository evidence is currently supported for Architecture only.

Validation and visual-check create temporary files through the operating-system temp directory, and visual-check writes bounded sidecars beside the HTML artifact. The caller must redirect temporary storage to an authorized D-drive root and select an authorized artifact directory.

## Ownership Decision

Archify owns:

- typed diagram IR and schemas;
- diagram-specific validation and structured diagnostics;
- layout, routing, port and label placement;
- SVG rendering and the standalone HTML viewer;
- composition checks and visual-check evidence;
- viewer exports and Architecture Delta.

Mouse Skill owns:

- diagram intent/capability routing;
- request normalization and backend selection;
- executable/version/capability discovery and invocation;
- receipt normalization and fail-closed status mapping;
- compatibility and fallback policy;
- task policy, artifact provenance, source/business truth, and Verification Gate completion.

## No-Vendor Decision

Do not copy or vendor Archify source, package metadata, schemas, renderers, layout, routing, viewer, validator, generated implementation files, examples, or build output into Mouse Skill. User-requested diagram artifacts are task outputs rather than vendored engine implementation. Do not import from the Archify checkout or interpret renderer internals at runtime.

The integration boundary is a subprocess invocation of the public CLI plus documented JSON input and receipt envelopes. Archify remains independently versioned, tested, installed, and upgraded.

## ARCHIFY_GAP

### Machine-readable discovery

The reviewed CLI has no `--version`, `version --json`, `doctor --json`, or `capabilities --json` contract. `doctor --json` is accepted as an unused argument and still emits human text. A PATH-only installation therefore cannot expose a deterministic engine version through the public CLI.

The bounded adapter workaround is to use public package metadata only when an explicit installation root is configured, combine that with exact public-help command/type detection and the `doctor` exit code, and fail closed when the required version or capability cannot be established. A future `doctor --json` or `capabilities --json` receipt should expose engine version, supported IR schema versions, commands, diagram types, and optional capabilities.

### Programmatic exports

The reviewed CLI has no unattended `export` command. Export formats are available through the delivered viewer. This does not block HTML delivery and visual-check, but a request for an independent programmatic PNG/SVG export must remain unsupported until Archify adds a public contract.

### Visual-check diagnostics

Visual-check returns structured status, artifact binding, containment, capture, and error information, but not the validate/deliver diagnostics envelope with `supportedFixes`. The adapter may map this to a Mouse Skill failure without inventing Archify diagnostics.

## Verification Evidence

The following native Windows, read-only discovery commands were run with temporary paths redirected to the D drive:

```text
node archify/bin/archify.mjs --help
node archify/bin/archify.mjs doctor
node archify/bin/archify.mjs --version
node archify/bin/archify.mjs doctor --json
node archify/bin/archify.mjs guide "Show an API request with Redis cache miss" --json
```

Observed results:

- help: exit `0`, five diagram types and the documented commands present;
- doctor: exit `0`, all required runtime files and validators ready;
- version: exit `2`, unsupported command;
- doctor with JSON flag: exit `0`, human-readable output rather than JSON;
- guide: exit `0`, valid advisory recommendation receipt selecting `sequence`.

These discovery checks do not replace the Mouse Skill adapter E2E validation, delivery, visual-check, provenance, and task-verification tests.

## License / Attribution

Archify is MIT licensed and identifies `tt-a1i/archify` as the external project. This task reuses no Archify source code. CLI invocation alone introduces no vendored MIT source; any future substantial copy must preserve the applicable copyright and permission notice.
