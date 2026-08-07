# Artifact Provenance Contract

## Storage

- Raw evidence is written only below the admitted project-local `ARTIFACT_ROOT`.
- Markdown context contains only bounded summaries, manifests, handoff data and links.
- Direct Execution creates neither root and does not load this module.
- Trace declares canonical absolute `repository_root`,
  `CONTEXT_ROOT=<repository_root>/codex_context`, and
  `ARTIFACT_ROOT=<repository_root>/codex_artifact`.
- Recorded file names are repository-relative POSIX paths. Absolute paths, backslashes, traversal,
  symlink/reparse ancestors, and root mismatches fail closed.
- Raw links bind an `artifact_id`, manifest-matching path, and raw content type. Context records use a
  bounded content type and may reference only artifact IDs present in the same manifest.

## Claims and knowledge

- Every completion-relevant claim uses `evidence_refs[{artifact_id,sha256}]` or digest-bound
  `source_links[{uri,sha256}]`.
- An evidence reference must resolve to an artifact with the same ID and SHA-256 in the supplied manifest;
  a raw trace link must also resolve to the manifest path.
- High-risk and forbidden-to-compress content must remain recallable from raw evidence.
- Knowledge proposals require a material rationale, classify each statement as `verified`, `assumption`,
  or `not_knowledge`, bind source/manifest digests, and include residual risk.
- A proposal never promotes itself to verified project knowledge.

## Integrity and redaction

- Manifest artifacts bind an ID, safe relative path, byte size, media type, redaction status, and SHA-256.
- Manifest, trace, claim, knowledge proposal, and bounded Context metadata are read through the shared
  anchored descriptor boundary with file and ancestor identity revalidation.
- Hashing, UTF-8 interpretation, and deterministic secret scanning use the bytes returned by that anchored
  read. A caller-reported `redacted` status is not sufficient when the bytes still contain secret material.
- `restricted` requires a verifiable platform storage/access capability. This repository currently has no
  such adapter, so `restricted` artifacts fail closed; the contract does not claim restricted support.

## Corrections

Only these trigger kinds are accepted:

- `user_explicit_correction`
- `repeated_error` with at least two occurrences
- `stable_project_gotcha` explicitly marked stable
- `user_explicit_request`

The writer is proposal-only, redacts secret-like strings and deduplicates by a stable fingerprint. It never edits `AGENTS.md`, `.agent/gotchas.md`, a skill, or a knowledge base directly.

`propose-correction` is payload-only: it returns `PROPOSAL_READY`, `written=false`, a stable fingerprint
and a redacted `proposal_only` object. The command has no proposal-root or receipt argument. A caller-made
JSON object is never a write capability, even if it claims an `allow` decision, an authorization source,
allowed roots or `no_touch` checks.

If the proposal is material enough to persist, the host must perform a fresh canonical Policy Enforcer
decision and read the live Scope Session in the same controlled write action. The host's normal Scope
Lock path/no-touch/diff enforcement owns that write; Artifact Provenance does not create a second receipt,
issuer, filesystem adapter or lifecycle.

The same anchored read is authoritative for size, identity, SHA-256, JSON interpretation, and secret
scanning, preventing check-then-read replacement races.
