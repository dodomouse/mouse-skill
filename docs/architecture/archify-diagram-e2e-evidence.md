# Archify Diagram Integration E2E Evidence

Status: accepted Wave D2 external-engine evidence

This document is the stable repository projection of an opt-in, native-Windows run against the
independent Archify checkout. The complete machine evidence and all generated artifacts remain
outside the repository under `D:\codex`; none of these paths is a production dependency.

## Final accepted run

- Run ID: `wave-d2-final-20260820-v3`
- Archify package: `2.15.0`
- Archify repository before/after HEAD:
  `82e63c9ec3cc169b87d2829faae061f3dac8dba1`
- Archify porcelain before/after: empty; `head_and_porcelain_unchanged=true`
- Profile: `showcase`
- Result: `7/7 pass` (`5` deliver, `1` compare, `1` stable-ID patch)
- Raw evidence:
  `D:\codex\mouse-skill-wave-d2\real-e2e-final-v3\output\wave-d2-final-20260820-v3\archify-e2e-evidence.json`
- Raw evidence identity: `284948` bytes, SHA-256
  `3e68104be5647febb983210c7e05b8f75d75764738c31c0d6427eb7577fd5780`

The runner invoked only the public Archify CLI through the Diagram facade. Every command used an
argv list with `shell=False`; temp, browser profile, source copies, requests, results, HTML,
receipts and captures were placed under the D-drive run roots.

| Case | Operation/phases | Exit | Checks | Normalized artifacts | Visual status | Task status |
|---|---|---:|---:|---:|---|---|
| architecture | validate → deliver → visual-check | 0 | 60/60 | 7 | pending | not_evaluated |
| workflow | validate → deliver → visual-check | 0 | 60/60 | 7 | pending | not_evaluated |
| sequence | validate → deliver → visual-check | 0 | 60/60 | 7 | pending | not_evaluated |
| dataflow | validate → deliver → visual-check | 0 | 60/60 | 7 | pending | not_evaluated |
| lifecycle | validate → deliver → visual-check | 0 | 60/60 | 7 | pending | not_evaluated |
| architecture compare | compare | 0 | 38/38 | 2 | not_requested | not_evaluated |
| architecture stable-ID patch | patch → validate → deliver → visual-check | 0 | 70/70 | 8 | pending | not_evaluated |

The five deliver cases used non-empty Typed IR candidates. The four compact workflow, sequence,
dataflow and lifecycle candidates are test-only data declared in the E2E matrix; they are not a
runtime converter, do not duplicate the Archify schema, and retain the identity of the public
example used as provenance.

## Operation-specific evidence

- Deliver: each validate/deliver receipt was schema version 1 with `ok=true`; its type, source,
  quality, output, composition/check counts and reported artifact identity matched independently
  recomputed bytes and SHA-256.
- Compare: base and head remained byte-identical before/after invocation; the receipt reported
  `completeness=complete`, an authored proof level, bound both source identities, matched the
  adjacent receipt sidecar and output identity, and proved the expected component/connection
  summary.
- Stable-ID patch: exactly one `cache` component was selected and only its `pos` changed to
  `[640, 100]`; the original source and patch envelope were unchanged. The synthetic mouse-owned
  patch receipt bound the patched source, after which Archify validate/deliver/visual-check all
  used that unchanged source.
- Across all cases, sources, baselines, patch envelopes, requests and public fixture origins had
  zero mutation; every phase and normalized artifact identity was recomputed from disk.

## Visual bundle

Six cases required visual-check (five deliver cases plus the patched architecture). The accepted
bundle contains 42 visual assets plus three auxiliary artifacts:

- 6 primary HTML artifacts;
- 6 visual receipts and 6 contact sheets;
- 24 screenshots: `1440x900` and `2048x1320`, light and dark, for every visual case;
- 1 compare HTML, 1 compare receipt and 1 patched source.

The review index is
`D:\codex\mouse-skill-wave-d2\real-e2e-final-v3\output\wave-d2-final-20260820-v3\visual-review\index.html`
(`13076` bytes, SHA-256
`88bcc729313feae6154a033cd23018f2867abd5d6fce45ede2dbaecb74ae7b81`). The manifest is
`D:\codex\mouse-skill-wave-d2\real-e2e-final-v3\output\wave-d2-final-20260820-v3\visual-review\manifest.json`
(`14648` bytes, SHA-256
`6ac9238fba1ea4ccddd534ff7319fee3e465873aca061e3feb6a83c993eda491`). It records bytes and
SHA-256 for every artifact and screenshot. The stable visual assessment is documented in
[Archify Diagram Visual Acceptance](./archify-diagram-visual-acceptance.md).

Automated containment/capture passed, but `visual_review_status` remains `pending` and
`human_review_status` remains `not_performed`. Engine evidence therefore proves only the diagram
contract; every DiagramResult keeps `task_verification.status=not_evaluated`.

The preceding `v2` run also completed all seven engine cases, but its external review manifest
omitted the patched-source auxiliary artifact while still counting it. That evidence inventory
was therefore superseded rather than accepted as final. The `v3` runner fails closed unless all
45 normalized artifacts are both counted and individually enumerated.

## Preserved first acceptance run

The first 7-case acceptance run is retained instead of being hidden. It completed architecture
deliver and stable-ID patch but failed workflow, sequence, dataflow, lifecycle and compare during
required visual-check because the public showcase examples overflowed vertically in this fixed
capture contract.

- Raw evidence:
  `D:\codex\mouse-skill-wave-d2\real-e2e-final\output\wave-d2-final-20260820\archify-e2e-evidence.json`
- Identity: `321889` bytes, SHA-256
  `61bfec8cbae8ee35b1de208746e8e9794efc76f32cb551b3ba1833319c72e888`
- Result: `2/7 pass`, `5/7 fail`; Archify HEAD/status still unchanged.

The accepted run did not add retries, sleeps, relaxed checks or a second rendering path. It used
deterministic, test-only minimal candidates for the four deliver types and correctly treated
compare as a receipt/identity operation without claiming a visual review that the acceptance
contract did not request.
