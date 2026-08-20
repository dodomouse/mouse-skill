# wuyong-diagram-designer

`wuyong-task-wizard` 按需加载的内部 Diagram Capability / Facade / Adapter，不是公开 Skill。

高质量、确定性的 diagram validation、layout、routing、SVG/HTML rendering、viewer、visual-check、export 与 architecture delta 默认由独立的 [tt-a1i/archify](https://github.com/tt-a1i/archify) Engine 提供（MIT License）。本模块不拥有或复制 Archify 的 IR、schema、renderer、layout、routing、viewer 或 diagram-specific validator，只通过其公开 CLI contract 集成。

`visual-check` 会在交付 HTML 旁生成 receipt 与 capture sidecars；required 模式使用与输入、CLI request/result 分离的 artifact 目录，避免 engine 输出覆盖 source 或 mouse-skill evidence。

mouse-skill 侧的稳定产物是：

- `DiagramRequest v1`：任务意图、mouse diagram kind、opaque source reference、输出和 fallback policy；
- `DiagramResult v1`：backend/routing/compatibility/fallback，以及与 task verification 分离的 engine evidence；
- `Stable-ID Patch v1`：精确语义 patch envelope，修改后仍须交给 Archify validate/deliver；
- 旧 `DiagramSpec 1.0`：显式 compatibility input，已不再是 canonical Diagram IR。

只有 diagram route 命中时才加载集成资料或探测后端。Archify 不可用、版本/能力不足或类型不支持时按 deterministic policy fail closed 或选择已明确允许的 legacy fallback；任何 engine failure 都不能伪装成 task PASS。
