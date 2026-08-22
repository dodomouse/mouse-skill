# Architecture Map

> 本文件是带源码 revision 的架构快照。JSON 块是唯一机器可读数据；正文不得把 candidate 或 unverified 改写为事实。

<!-- BEGIN ARCHITECTURE_MAP_DATA -->
```json
{
  "schema_version": "wuyong-architecture-map/v1",
  "map_id": "ARCH-PROJECT",
  "project": {
    "name": "project-name",
    "repository": "owner/repository",
    "revision": "git-commit-or-content-digest",
    "working_tree": "clean"
  },
  "snapshot": {
    "generated_at": "2026-08-22T00:00:00+08:00",
    "evidence_scope": "static",
    "runtime_verified": false
  },
  "scope": {
    "included": [],
    "excluded": [],
    "assumptions": [],
    "constraints": []
  },
  "sources": [],
  "domains": [],
  "bounded_contexts": [],
  "modules": [],
  "contracts": [],
  "dependencies": [],
  "quality_scenarios": [],
  "decisions": [],
  "review_findings": [],
  "refactoring": [],
  "gaps": []
}
```
<!-- END ARCHITECTURE_MAP_DATA -->

## 阅读规则

- 稳定 ID 前缀：`SRC-`、`DOM-`、`CTX-`、`MOD-`、`CON-`、`DEP-`、`QAS-`、`ADR-`、`FND-`、`REF-`、`GAP-`。
- `lifecycle_state`：`proposed | accepted | current | transitional | deprecated | retired`。
- `evidence_status`：`verified_static | verified_runtime | candidate | unverified | stale`。
- 所有 `*_ref` / `*_refs` 必须引用本 Map 已声明稳定 ID或真实 ADR ID。

## 架构摘要

从 JSON 数据生成简短 current / target / delta 摘要；不要维护另一套事实。
