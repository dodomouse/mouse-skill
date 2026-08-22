# mouse-finance Architecture Map 示例

> 只读静态快照；源仓库工作树在采集时为 dirty，但本示例引用文件与 HEAD 一致。未启动 Web、API、Worker 或 PostgreSQL。

<!-- BEGIN ARCHITECTURE_MAP_DATA -->
```json
{
  "schema_version": "wuyong-architecture-map/v1",
  "map_id": "ARCH-MOUSE-FINANCE",
  "project": {"name": "mouse-finance", "repository": "dodomouse/mouse-finance", "revision": "a4e9e3aa932bd091ab1ed0f6038415a66a88478f", "working_tree": "dirty"},
  "snapshot": {"generated_at": "2026-08-22T00:00:00+08:00", "evidence_scope": "static", "runtime_verified": false},
  "scope": {"included": ["apps", "domains", "packages", "integrations", "contracts", "docs/decisions"], "excluded": ["dirty uncommitted Business Map claims", "runtime behavior"], "assumptions": [], "constraints": ["single PostgreSQL database", "six owned schemas", "no cross-domain foreign keys"]},
  "sources": [
    {"id": "SRC-FIN-README", "path": "README.md", "revision": "a4e9e3a", "evidence_status": "verified_static"},
    {"id": "SRC-FIN-ARCH", "path": "docs/architecture/final-directory-structure.md", "revision": "a4e9e3a", "evidence_status": "verified_static"},
    {"id": "SRC-FIN-ADR", "path": "docs/decisions/", "revision": "a4e9e3a", "evidence_status": "verified_static"}
  ],
  "domains": [
    {"id": "DOM-FIN-RESEARCH", "name": "Investment Research", "type": "core", "lifecycle_state": "current", "evidence_status": "verified_static", "source_refs": ["SRC-FIN-README"]}
  ],
  "bounded_contexts": [
    {"id": "CTX-FIN-MACRO", "name": "Macro", "domain_refs": ["DOM-FIN-RESEARCH"], "owned_data": ["macro schema"], "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "CTX-FIN-MEDIA", "name": "Media", "domain_refs": ["DOM-FIN-RESEARCH"], "owned_data": ["media schema"], "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "CTX-FIN-INDEX", "name": "Index", "domain_refs": ["DOM-FIN-RESEARCH"], "owned_data": ["index_data schema"], "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "CTX-FIN-ETF", "name": "ETF", "domain_refs": ["DOM-FIN-RESEARCH"], "owned_data": ["etf schema"], "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "CTX-FIN-STOCK", "name": "Stock", "domain_refs": ["DOM-FIN-RESEARCH"], "owned_data": ["stock schema"], "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "CTX-FIN-QUANT", "name": "Quant", "domain_refs": ["DOM-FIN-RESEARCH"], "owned_data": ["quant schema"], "lifecycle_state": "current", "evidence_status": "verified_static"}
  ],
  "modules": [
    {"id": "MOD-FIN-WEB", "path": "apps/web", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-FIN-API", "path": "apps/api", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-FIN-WORKER", "path": "apps/worker", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-FIN-DOMAINS", "path": "domains/{macro,media,index,etf,stock,quant}", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-FIN-SHARED", "path": "packages/{python,typescript}", "rule": "domain-neutral contracts and infrastructure only", "lifecycle_state": "current", "evidence_status": "verified_static"}
  ],
  "contracts": [
    {"id": "CON-FIN-HTTP", "name": "/api/{domain}", "provider_ref": "MOD-FIN-API", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "CON-FIN-OPENAPI", "name": "OpenAPI V7 and generated TypeScript client", "provider_ref": "MOD-FIN-API", "consumer_ref": "MOD-FIN-WEB", "lifecycle_state": "current", "evidence_status": "verified_static"}
  ],
  "dependencies": [
    {"id": "DEP-FIN-WEB-DOMAINS", "from_ref": "MOD-FIN-WEB", "to_ref": "MOD-FIN-DOMAINS", "rule": "allowed", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "DEP-FIN-API-DOMAINS", "from_ref": "MOD-FIN-API", "to_ref": "MOD-FIN-DOMAINS", "rule": "allowed composition root", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "DEP-FIN-DOMAINS-SHARED", "from_ref": "MOD-FIN-DOMAINS", "to_ref": "MOD-FIN-SHARED", "rule": "allowed; no financial formulas in shared", "lifecycle_state": "current", "evidence_status": "verified_static"}
  ],
  "quality_scenarios": [],
  "decisions": [
    {"id": "ADR-FIN-0001", "path": "docs/decisions/ADR-0001-models-owned-by-business-domain.md", "lifecycle_state": "accepted", "evidence_status": "verified_static"},
    {"id": "ADR-FIN-0010", "path": "docs/decisions/ADR-0010-no-cross-domain-foreign-keys.md", "lifecycle_state": "accepted", "evidence_status": "verified_static"}
  ],
  "review_findings": [
    {"id": "FND-FIN-COMPOSITION", "summary": "Index/ETF/Stock coordination occurs at apps/api composition root; stable export compliance needs review", "evidence_status": "candidate"}
  ],
  "refactoring": [],
  "gaps": [
    {"id": "GAP-FIN-RUNTIME", "summary": "runtime behavior was not executed", "evidence_status": "unverified"},
    {"id": "GAP-FIN-ADR", "summary": "ADR number collisions and index drift exist", "evidence_status": "verified_static"},
    {"id": "GAP-FIN-PORT", "summary": "documented API port differs between architecture text and active settings", "evidence_status": "verified_static"}
  ]
}
```
<!-- END ARCHITECTURE_MAP_DATA -->

## 摘要

当前形态是 domain-owned modular monolith：单 Web、单 API composition、单 Worker、单 PostgreSQL 六 schema。示例展示的是静态结构证据，不是运行验收。
