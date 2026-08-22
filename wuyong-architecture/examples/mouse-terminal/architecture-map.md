# mouse-terminal Architecture Map 示例

> 基于干净 `main` 的只读静态快照；本轮未启动 Electron、终端会话或网络连接。

<!-- BEGIN ARCHITECTURE_MAP_DATA -->
```json
{
  "schema_version": "wuyong-architecture-map/v1",
  "map_id": "ARCH-MOUSE-TERMINAL",
  "project": {"name": "mouse-terminal", "repository": "dodomouse/mouse-terminal", "revision": "d3213f7561cdf997a8c51dc415d175e18537f9b1", "working_tree": "clean"},
  "snapshot": {"generated_at": "2026-08-22T00:00:00+08:00", "evidence_scope": "static", "runtime_verified": false},
  "scope": {"included": ["app", "mouse-terminal-* packages", "plugin contracts", "agent supervisor defaults"], "excluded": ["runtime UI", "live SSH/Telnet/serial sessions"], "assumptions": ["package boundaries are implementation modules, not automatically accepted bounded contexts"], "constraints": ["plugin-based composition", "agent automation default-off"]},
  "sources": [
    {"id": "SRC-TERM-README", "path": "README.zh-CN.md", "revision": "d3213f7", "evidence_status": "verified_static"},
    {"id": "SRC-TERM-PACKAGES", "path": "mouse-terminal-*/package.json", "revision": "d3213f7", "evidence_status": "verified_static"},
    {"id": "SRC-TERM-PLUGINS", "path": "app/src/plugins.ts", "revision": "d3213f7", "evidence_status": "verified_static"},
    {"id": "SRC-TERM-AGENT", "path": "mouse-terminal-agent-supervisor/src/config.ts", "revision": "d3213f7", "evidence_status": "verified_static"}
  ],
  "domains": [
    {"id": "DOM-TERM-WORKSPACE", "name": "Terminal Workstation", "capabilities": ["terminal emulation", "session management", "SSH", "Telnet", "serial", "plugins"], "lifecycle_state": "current", "evidence_status": "verified_static", "source_refs": ["SRC-TERM-README"]}
  ],
  "bounded_contexts": [
    {"id": "CTX-TERM-SESSION", "name": "Terminal Workspace and Session", "domain_refs": ["DOM-TERM-WORKSPACE"], "lifecycle_state": "proposed", "evidence_status": "candidate"},
    {"id": "CTX-TERM-CONNECTION", "name": "Connection Adapters", "domain_refs": ["DOM-TERM-WORKSPACE"], "lifecycle_state": "proposed", "evidence_status": "candidate"},
    {"id": "CTX-TERM-PLATFORM", "name": "Plugin and Configuration Platform", "domain_refs": ["DOM-TERM-WORKSPACE"], "lifecycle_state": "proposed", "evidence_status": "candidate"},
    {"id": "CTX-TERM-AGENT", "name": "Agent Supervision", "domain_refs": ["DOM-TERM-WORKSPACE"], "lifecycle_state": "proposed", "evidence_status": "candidate"}
  ],
  "modules": [
    {"id": "MOD-TERM-CORE", "path": "mouse-terminal-core", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-TERM-TERMINAL", "path": "mouse-terminal-terminal", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-TERM-CONNECTIONS", "path": "mouse-terminal-{local,ssh,serial,telnet}", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-TERM-SETTINGS", "path": "mouse-terminal-settings", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-TERM-ELECTRON", "path": "mouse-terminal-electron", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "MOD-TERM-AGENT", "path": "mouse-terminal-agent-supervisor", "context_ref": "CTX-TERM-AGENT", "lifecycle_state": "current", "evidence_status": "verified_static"}
  ],
  "contracts": [
    {"id": "CON-TERM-PLUGIN", "name": "mouse-terminal-* / legacy terminus-* plugin contract", "provider_ref": "MOD-TERM-CORE", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "CON-TERM-AGENT-SAFE-DEFAULT", "name": "agent supervision default-off and observe-only", "provider_ref": "MOD-TERM-AGENT", "lifecycle_state": "current", "evidence_status": "verified_static"}
  ],
  "dependencies": [
    {"id": "DEP-TERM-TERMINAL-CORE", "from_ref": "MOD-TERM-TERMINAL", "to_ref": "MOD-TERM-CORE", "rule": "peer dependency", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "DEP-TERM-CONNECTION-TERMINAL", "from_ref": "MOD-TERM-CONNECTIONS", "to_ref": "MOD-TERM-TERMINAL", "rule": "peer dependency", "lifecycle_state": "current", "evidence_status": "verified_static"},
    {"id": "DEP-TERM-AGENT-TERMINAL", "from_ref": "MOD-TERM-AGENT", "to_ref": "MOD-TERM-TERMINAL", "rule": "peer dependency", "lifecycle_state": "current", "evidence_status": "verified_static"}
  ],
  "quality_scenarios": [
    {"id": "QAS-TERM-AUTOMATION-SAFETY", "scenario": "fresh installation keeps agent actions, recovery, decisions, persistence and raw output disabled", "evidence_status": "verified_static"}
  ],
  "decisions": [],
  "review_findings": [
    {"id": "FND-TERM-CONTEXTS", "summary": "technical plugin packages need business validation before promotion to bounded contexts", "evidence_status": "candidate"}
  ],
  "refactoring": [],
  "gaps": [
    {"id": "GAP-TERM-RUNTIME", "summary": "Electron and connection behavior not runtime verified", "evidence_status": "unverified"},
    {"id": "GAP-TERM-LEGACY-PLUGIN", "summary": "legacy terminus-* compatibility lifecycle is not captured in an ADR", "evidence_status": "candidate"}
  ]
}
```
<!-- END ARCHITECTURE_MAP_DATA -->

## 摘要

现有插件包边界和 peer dependencies 有静态证据；四个 Bounded Context 仍是待业务确认的候选，避免把技术包结构直接冒充领域边界。
