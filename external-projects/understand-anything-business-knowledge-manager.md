# Understand-Anything Business Knowledge Manager Reference

## Source Metadata

- project: Understand-Anything
- source type: external reference project
- local review date: 2026-11-05
- observed revision: `4e6d3299017a7432da15957874992837a315c5b4`
- latest stable: `v2.9.0` (unchanged)
- vendor policy: no-vendor
- install external tool: false
- copy external source: false

## Short Summary

This record tracks why `wuyong-business-map` absorbs generic business-knowledge governance ideas and `wuyong-code-map` absorbs deterministic code-graph projections while both remain original aiskill-native implementations.

## Claim Map

- Source, knowledge page, ontology, graph and index should be separate governance layers.
- Deterministic scan and manifest should precede implicit relationship proposals.
- Graph validation must check references, types and provenance.
- Explorer or dashboard output is a projection, not a fact source.

## Adoption Matrix

| Idea | Adopted | Local Implementation |
| --- | --- | --- |
| Graph projection | yes | generic graph rules and scripts |
| Source/page/schema layering | yes | source and claim rules |
| Graph validation | yes | `business_graph_validate.py` |
| Guided tour | deferred | future proposal only |
| Upstream private format | no | target KB config controls layout |
| Upstream source / dashboard / prompt | no | no-vendor boundary |

## Adopted Ideas

- graph-first understanding
- deterministic manifest
- referential graph validation
- derived guided tour / explorer concept

## Rejected Ideas

- installation
- source copy
- dashboard copy
- prompt copy
- plugin metadata copy
- external auto-update or hook behavior

## No-Vendor Decision

```yaml
decision: adopt-into-existing-public-skills
current_owners:
  - wuyong-business-map
  - wuyong-code-map
vendor_policy: no-vendor
install_external_tool: false
copy_external_source: false
```

## Local Implementation Mapping

`wuyong-business-map` implements source registry, claim-source mapping, ontology rules, business graph validation, document-generation policy and verification-gap governance. `wuyong-code-map` owns deterministic code topology, impact queries and graph projections.

## Risks

- Future adapter work could accidentally replace target KB-native layout.
- External project changes may tempt source copying; this remains blocked without explicit governance approval.

## Follow-up

- Update this record and `upstream-audits/understand-anything-business-knowledge-manager-adoption.md` before changing local adoption scope.

## 2026-11-05 Review

The historical business-knowledge-manager name refers to a retired local Skill, not a second external repository.
The [eight-commit comparison](https://github.com/Egonex-AI/Understand-Anything/compare/f2d0164f72fe678805c34245a6df36acededfebd...4e6d3299017a7432da15957874992837a315c5b4)
adds no change requiring Business Map admission or canonical governance changes. A related Python relative-import
omission was reproduced and fixed in the local Code Map AST extractor, with regression coverage. Relative imports
remain unresolved implementation candidates. Source/page/claim authority and the no-vendor boundary are unchanged.
