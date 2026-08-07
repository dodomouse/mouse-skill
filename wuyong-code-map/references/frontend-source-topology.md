# Frontend Source Topology

Frontend source mapping is part of Code Map, not a separate module. Read-only candidates include routes,
page entries, reused components, controls, state dependencies, API calls, permission branches, i18n constants,
tests, mocks and project documentation.

Every page/component candidate records a repository-relative POSIX source path, at least one evidence reference and
`verified|likely|unverified` confidence. Static names and test candidates do not become verified behavior.
Business meaning and executable click paths belong to Business Map.

Use `scripts/frontend_source_map_validate.py` with `templates/frontend-source-map.schema.json`.
