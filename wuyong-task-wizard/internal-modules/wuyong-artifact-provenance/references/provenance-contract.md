# Artifact Provenance Contract

## Storage

- Raw evidence is written only below the admitted project-local `ARTIFACT_ROOT`.
- Markdown context contains only bounded summaries, manifests, handoff data and links.
- Direct Execution does not load this module or create Managed provenance. The separate Wizard Session
  Store may create both roots for its newest-three bounded archive, but that manifest is not this module's
  claim/provenance contract and has no completion or resume authority.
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
- An unrequested proposal never promotes itself to verified project knowledge. An explicit current-task
  knowledge/correction write may persist it through the canonical Policy and live Scope path without another confirmation.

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

If the current task explicitly requests persistence, the host performs the canonical Policy Enforcer
decision and reads the live Scope Session in the same controlled write action. The current task is the
authorization source, so Artifact Provenance does not request another answer or create a second receipt,
issuer, filesystem adapter or lifecycle. Without an explicit write
request, the payload remains proposal-only.

The same anchored read is authoritative for size, identity, SHA-256, JSON interpretation, and secret
scanning, preventing check-then-read replacement races.
