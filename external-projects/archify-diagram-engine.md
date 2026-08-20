# Archify Diagram Engine

## Upstream Summary

- Project: Archify
- Repository: <https://github.com/tt-a1i/archify>
- Version reviewed: `2.15.0`
- Commit reviewed: `82e63c9ec3cc169b87d2829faae061f3dac8dba1`
- Review date: 2026-08-19
- License: MIT
- Local classification: independent external Diagram Engine invoked through its public CLI

Archify owns typed diagram IR, schema validation, diagram-specific layout and routing, composition checks, rendering, the interactive HTML viewer, visual-check evidence, exports, and Architecture Delta. Mouse Skill does not adopt those implementations; it calls the engine through a stable process boundary.

## Local Integration Boundary

The local integration is limited to:

- diagram capability and type routing in `wuyong-diagram-designer`;
- executable, version, and capability discovery;
- input normalization and typed-IR pass-through;
- construction of public Archify CLI invocations;
- exit-code, stdout, stderr, JSON receipt, and diagnostics normalization;
- policy, artifact provenance, and task-verification integration;
- deterministic compatibility and fallback decisions.

The integration must not:

- vendor or copy Archify source, package metadata, schemas, renderers, layout, routing, viewer, validators, generated implementation files, or build outputs;
- import modules from the Archify repository;
- inspect geometry or renderer internals at runtime;
- install or route Archify's upstream `SKILL.md` as a Mouse Skill capability;
- treat an Archify validation receipt as proof that the diagram matches business or code truth.

## Public CLI Contract Used

The primary checked delivery path is:

```text
archify validate <type> <input.json> --quality showcase --json
archify deliver <type> <input.json> <output.html> --quality showcase --json
archify visual-check <output.html> --json
```

Architecture Delta may additionally use:

```text
archify compare architecture <base.json> <head.json> <output.html> --json
```

`archify guide <scenario> --json` is advisory type-selection evidence. `archify doctor` is an availability check only. Raw `render` output is not the primary acceptance path because it does not run the final artifact checker or emit the delivery receipt.

Formal configuration may resolve Archify from PATH, an explicit executable, or an explicit installation root. The implementation must not embed a developer checkout path.

## Evidence Boundary

Archify receipts are diagram-engine evidence. They may prove schema, layout, routing, composition, rendering, artifact hashes, containment captures, or pinned repository references according to the command used.

Mouse Skill remains authoritative for task scope, source correctness, business and code truth, command evidence, artifact provenance, policy, and completion status. In particular:

```text
Archify PASS != Mouse Skill task PASS
```

Automated `visual-check` always leaves perceptual `visualReview` pending. A skipped visual check or non-zero exit is never success.

## Compatibility And Fallback

Archify natively supports `architecture`, `workflow`, `sequence`, `dataflow`, and `lifecycle`. Unsupported semantic types may use an explicitly documented compatibility or legacy fallback. Fallback is also permitted when the executable is unavailable or the required version/capability is unsupported.

Invocation, validation, delivery, and visual-check failures fail closed. They must not silently select another renderer after Archify has accepted the route.

Stable-ID patch orchestration may remain local, but it edits typed source and returns it to Archify for validation and delivery. It does not duplicate Archify rendering or validation.

## ARCHIFY_GAP

The reviewed CLI has no machine-readable version/capability endpoint: `--version` is unsupported, while `doctor` has no JSON contract. Explicit-root discovery may read public package metadata as a bounded workaround; an unknown or unsupported version/capability must fail closed.

The reviewed CLI also has no unattended `export` command. Separate PNG, JPEG, WebP, SVG, WebM, and Share Card exports are viewer capabilities. Mouse Skill must report an unsupported programmatic export rather than reproduce the exporter.

`visual-check` reports structured status and evidence but does not expose the same `diagnostics[].supportedFixes` envelope as validate/deliver. The adapter may normalize the failure without attributing invented repair advice to Archify.

## Update Checklist

1. Review the upstream release, `README.md`, `SKILL.md`, `package.json`, public CLI help, schemas, and receipt contracts.
2. Update `upstream-audits/archify-diagram-engine.md` with the reviewed version, commit, contract changes, and license status.
3. Keep the integration CLI-only and no-vendor; do not broaden it to source imports or renderer ownership.
4. Re-run adapter, routing, boundary, compatibility, provenance, and verification tests.
5. Run the external-project registry validator.

## License / Attribution

External engine: `tt-a1i/archify`. License: MIT.

This repository invokes Archify through its public CLI and does not copy Archify code. User-requested diagram artifacts remain ordinary task outputs, not vendored engine implementation. Any future substantial code reuse requires a separate governance decision and preservation of the applicable MIT notice.
