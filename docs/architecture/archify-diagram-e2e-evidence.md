# Archify Diagram Integration E2E Evidence

Status: accepted Wave D3 external-engine evidence

This document is the stable repository projection of an opt-in native-Windows run against the
independent Archify checkout. Complete machine evidence remains under `D:\codex`; these external
paths are evidence locations, not production dependencies.

## Final accepted run

- Run ID: `wave-d3-medium-final-20260820-06`
- Archify package: `2.16.0`
- Archify repository HEAD before/after:
  `89b4554ccc8d03cfed62603568099582cba62334`
- Archify HEAD and porcelain identity before/after: unchanged
- Profile: `showcase`
- Result: `7/7 pass` (`5` deliver, `1` compare, `1` stable-ID patch)
- Raw evidence:
  `D:\codex\mouse-skill-wave-d3\medium-e2e\wave-d3-medium-final-20260820-06\archify-e2e-evidence.json`
- Raw evidence identity: `404916` bytes, SHA-256
  `40afd96710404defac1bb46e815935d4915439c6290310ca1b1f0e6012b2af75`

The runner invoked only the public Archify CLI through the Diagram facade. Commands used argv
lists with no shell. Inputs, requests/results, temp state, browser profiles and artifacts were
separated under the authorized D-drive roots.

| Case | Operation/phases | Result | Automated objectives | Visual status | Task status |
|---|---|---|---|---|---|
| architecture | validate → deliver → export → visual-check | pass | 10/10 | pending | not_evaluated |
| workflow | validate → deliver → export → visual-check | pass | 10/10 | pending | not_evaluated |
| sequence | validate → deliver → export → visual-check | pass | 10/10 | pending | not_evaluated |
| dataflow | validate → deliver → export → visual-check | pass | 10/10 | pending | not_evaluated |
| lifecycle | validate → deliver → export → visual-check | pass | 10/10 | pending | not_evaluated |
| architecture compare | compare | pass | not requested | not_requested | not_evaluated |
| architecture stable-ID patch | patch → validate → deliver → export → visual-check | pass | 10/10 | pending | not_evaluated |

The five deliver cases use non-empty medium-production Typed IR candidates. Candidate
materialization is test-only provenance data, not a runtime converter and not a copy of the
Archify schema.

## Contract and identity evidence

- Deliver: each successful Archify deliver JSON stdout was byte-identical to the exact same-stem
  delivery receipt sidecar. The sidecar bound the source and final HTML; paths, bytes and
  SHA-256 were independently recomputed.
- Export: each of the six visual cases published receipt-bound SVG and PNG using Archify's
  public `export` command. Signatures, paths, bytes and SHA-256 matched recomputation.
- Visual-check: each visual receipt bound the delivered HTML and sidecars. All ten objectives
  passed with zero diagnostics for every visual case.
- Compare: base/head inputs remained byte-identical. The public receipt bound both inputs, the
  delta HTML and its same-stem sidecar, and reported complete authored evidence.
- Stable-ID patch: exactly one requested stable-ID target changed. The original source and patch
  envelope remained unchanged; the patched source then passed validate, deliver, export and
  visual-check.
- Repository safety: the runner recorded identical Archify HEAD and porcelain snapshots before
  and after the run. The checkout was already dirty with this task's release work; the E2E did
  not mutate it.

## Artifact inventory

The accepted bundle enumerates `63` normalized artifacts: `60` visual assets plus `3` auxiliary
artifacts.

- 6 primary HTML artifacts and 6 same-stem delivery receipts;
- 6 SVG and 6 PNG exports;
- 6 visual receipts, 6 contact sheets and 24 screenshots (`1440x900` and `2048x1320`, light and
  dark, for each visual case);
- 1 compare HTML, 1 compare receipt and 1 patched source.

External review index:
`D:\codex\mouse-skill-wave-d3\medium-e2e\wave-d3-medium-final-20260820-06\visual-review\index.html`
(`14792` bytes, SHA-256
`954eb8dba4f318bcdbda9b271c1b4348609f6a768324aea9b1015397c5ef17ba`).

External review manifest:
`D:\codex\mouse-skill-wave-d3\medium-e2e\wave-d3-medium-final-20260820-06\visual-review\manifest.json`
(`19311` bytes, SHA-256
`fc97a62eddb31206ac548d3fadf0ddf5686e8acdb709095008aca546ccf1e3a2`).

For durable review without depending on the external run root, the five unpatched deliver types'
SVG/PNG exports and their identities are projected into
[`wave-d3-diagram-review/`](./wave-d3-diagram-review/README.md). Its
[`manifest.json`](./wave-d3-diagram-review/manifest.json) binds this evidence SHA, all ten
objective IDs, semantic inventories and the ten projected file identities. The patched export
remains in raw evidence and is not represented as a sixth repository review pair.

Automated containment, capture, export and objective checks passed. Nevertheless,
`visual_review_status=pending`, `human_review_status=not_performed`, and every DiagramResult keeps
`task_verification.status=not_evaluated`. Engine evidence does not establish subjective visual
approval, business truth or task completion.

## Preserved historical evidence

Wave D2 remains historical evidence for the Archify 2.15 delivery/visual-check boundary. Its
accepted run `wave-d2-final-20260820-v3` passed five deliver cases, compare and stable-ID patch,
but did not prove a public headless export contract. Wave D3 supersedes D2 as the current
acceptance projection because Archify 2.16 adds public receipt-bound SVG/PNG export and the
ten-objective automated checks.

Attempts `-02` and `-03` failed final evidence collection on Windows SafeNet-protected Python
identities; `-05` later failed closed on a stale mixed-EOL fixture digest. They are retained as
failed runs and are not acceptance evidence. Run `-06` is the accepted fresh result after the
trusted-source identity and canonical-LF fixture boundaries were applied consistently.
