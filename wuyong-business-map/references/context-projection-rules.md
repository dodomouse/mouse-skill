# Lightweight CONTEXT Projection

## Load condition

Only load this reference after a Business Map build/update changes ontology,
core entities, aliases or relationships, or when the user explicitly requests
a CONTEXT projection refresh/check. Ordinary tasks and Business Map bootstrap
do not load it or create the projection.

## Contract

- Business Map remains the source of truth. `projections/CONTEXT.md` is a
  deterministic Agent Language Pack, never a second knowledge base.
- Configure core entities with `context_projection.core_entity_ids`. If that
  list is absent, only nodes explicitly marked `context_priority: core` or
  `priority: critical|high` are candidates.
- A projected core entity must be `reviewed`, have a verified evidence status,
  and close both `source_ids` and `claim_ids`. Selected candidates that fail
  this contract block generation.
- Aliases and relationships are emitted only from structured records with
  closed source/claim references. Free-form summary and claim text are never
  copied.
- `review_required`, draft, structure-only and static-code candidates do not
  become Agent context facts. Deprecated aliases enter Avoid; conflicts enter
  Important Ambiguities.
- Important Ambiguities may represent identity, alias, or claim/value conflict.
  A claim/value conflict may concern one canonical entity and must retain the
  predicate, conflicting values, claim refs and source closure; it does not
  require two entity IDs. Only unresolved conflicts backed by reviewed,
  closed evidence may be rendered. Candidate prose is never copied into
  CONTEXT.
- The projection contains only vocabulary, aliases, core entity identity,
  selected relationships, explicit ambiguities and canonical artifact
  pointers. It excludes source metadata, claim prose, raw evidence and the
  complete graph.
- Empty Business Maps do not create a projection. Refreshing an empty map may
  remove only a file carrying this generator's ownership marker.
- Final CONTEXT is generated only from a committed canonical snapshot. A
  prepared or publishing admission transaction cannot write the final file.
  PROJECT first refreshes Knowledge Pages, then Coverage, then CONTEXT, and
  finally checks the projection manifest/bytes against the same committed
  canonical digest.

Optional target configuration:

```yaml
target_kb:
  context_projection_path: projections/CONTEXT.md

context_projection:
  core_entity_ids:
    - BUS-CUSTOMER
  max_entities: 24
  max_relationships: 32
```

## Freshness

The generated header records the projection schema, graph manifest path and
version, manifest digest, and aggregate canonical source digest. Source lists
are normalized before hashing, so record ordering does not create drift.

`check` recomputes the complete Markdown and compares bytes. A changed source
hash is stale source; the same source hash with different Markdown is manual or
generator drift. Either condition fails validation. Regeneration is the only
supported repair; do not hand-edit the projection.

A source update or supersession must invalidate dependent claims before any
same-Pack refresh. Until a reviewed evidence-backed refresh is committed and
PROJECT completes, `check` must report the previous CONTEXT as stale or invalid;
an updated Source alone cannot make old dependent facts current.

```bash
python3 wuyong-business-map/scripts/business_context_projection.py generate \
  --kb-root .business-map --format json
python3 wuyong-business-map/scripts/business_context_projection.py check \
  --kb-root .business-map --format json
```
