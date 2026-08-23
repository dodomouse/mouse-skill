# Upstream Audit: code-review-graph Adoption

## Source Metadata

- source: `tirth8205/code-review-graph`
- reviewed revision: `2c6dae32643572ee528eb9b77dbcc17f58f3a8c9`
- reviewed URL: `https://github.com/tirth8205/code-review-graph/tree/2c6dae32643572ee528eb9b77dbcc17f58f3a8c9`
- license at reviewed revision: MIT
- review date: 2026-08-22
- integration mode: concept-level, provider-neutral, no-vendor

## Local Decision

The local implementation remains original `wuyong-code-map` code. The upstream repository is not installed,
executed, imported, copied, or registered as a Skill/Module. An external provider may contribute only a pinned
artifact plus a strict manifest; accepted output is downgraded to candidate/unverified Unified Graph IR changes.

## Adoption Matrix

| Upstream idea | Decision | Local implementation |
| --- | --- | --- |
| SHA-256 no-op incremental update | adopt | development diff returns a true no-op without rewriting graph or manifest |
| reverse-dependent reparse | adopt with tighter bound | previous graph, depth exactly 1, fixed edge allowlist and explicit truncation |
| deleted-node edge cleanup | adopt with stronger receipt | every removed node enumerates incident removed edges |
| external graph integration | adopt as provider-neutral intake | pinned revision/artifact digest plus canonical manifest/candidate digest; declared coverage/capabilities/gaps; candidate-only Graph IR changeset |
| Tree-sitter parser implementation | defer | no new parser/runtime dependency in this adoption |
| MCP server, installer and repository hooks | reject | Wizard and existing installers remain the only local lifecycle owners |
| community detection as architecture truth | reject | communities, hubs and bridges may only be review candidates |
| upstream risk score as completion evidence | reject | Verification Gate remains completion authority |

## Accepted Edge Semantics

The reverse dependency closure permits only:

```text
imports | 导入依赖 | calls | 调用 | 调用接口 | 调用服务
```

The edge direction is dependent/caller to dependency/callee. A changed target therefore follows incoming edges
to find files that may require reparsing. The closure depth is fixed at one; selected files and receipt edges are
both bounded. Missing ownership/index facts and omitted dependents are reported through status, blind spots and
`closure_truncated`, never hidden. `complete` requires `full_build_completed=true` and `coverage_status=full`;
otherwise the closure stays `partial` with `dependency_edge_coverage_partial`.

## Provider Boundary

- fixed 40- or 64-hex source revision is mandatory;
- exact artifact bytes must match `sha256:<64 lowercase hex>`;
- canonical manifest/candidate content and provider extractor version are bound to Evidence and ChangeSet identity;
- coverage, capabilities and gaps are explicit and validated;
- node/edge types and source paths must stay within declared coverage;
- provider claims cannot set verified status, freshness or confidence;
- output facts are always `unverified`, `low`, `unknown`, candidate-only and non-blocking;
- a non-zero provider revision requires the exact base graph and produces an applicable add/update/remove delta;
- the provider executable is never invoked and its artifact is never vendored.

## Known Gaps

- Static imports/calls cannot prove dynamic dispatch, dependency injection, reflection, generated code or runtime order.
- A depth-one reverse closure intentionally trades recall for bounded cost; truncation must remain visible.
- Same-hash no-op only proves unchanged scanned bytes, not unchanged external behavior.
- Provider artifact integrity proves byte identity, not semantic correctness.

## Re-review Trigger

Re-review the fixed upstream source before changing the edge allowlist, introducing a parser/provider runtime,
copying upstream material, or treating provider output as stronger than candidate evidence.
