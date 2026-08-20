# wuyong-diagram-designer

`wuyong-task-wizard` 按需加载的内部 Diagram Capability / Facade / Adapter，不是公开 Skill。

用户只调用公开 `$wuyong-task-wizard`。明确 diagram intent 由 Wizard 的确定性 activation bridge 路由到本模块，并从 internal module registry 解析 facade；普通任务或明确“不要画图”的请求不会启动 facade，也不会探测 Archify。

高质量、确定性的 diagram validation、layout、routing、SVG/HTML rendering、viewer、visual-check、export 与 architecture delta 默认由独立的 [tt-a1i/archify](https://github.com/tt-a1i/archify) Engine 提供（MIT License）。本模块不拥有或复制 Archify 的 IR、schema、renderer、layout、routing、viewer 或 diagram-specific validator，只通过其公开 CLI contract 集成。

`visual-check` 会在交付 HTML 旁生成 receipt 与 capture sidecars；required 模式使用与输入、CLI request/result 分离的 artifact 目录，避免 engine 输出覆盖 source 或 mouse-skill evidence。普通五类 deliver 可经 Archify public `export` 命令额外发布 receipt-bound SVG/PNG；mouse-skill 不抽取 HTML 内联 SVG，也不复制 viewer exporter。

mouse-skill 侧的稳定产物是：

- `DiagramRequest v1`：任务意图、mouse diagram kind、opaque source reference、输出和 fallback policy；
- `DiagramResult v1`：backend/routing/compatibility/fallback，以及与 task verification 分离的 engine evidence；
- `Stable-ID Patch v1`：精确语义 patch envelope，修改后仍须交给 Archify validate/deliver；
- 旧 `DiagramSpec 1.0`：显式 compatibility input，已不再是 canonical Diagram IR。

只有 diagram route 命中时才加载集成资料或探测后端。Archify 不可用、版本/能力不足或类型不支持时按 deterministic policy fail closed 或选择已明确允许的 legacy fallback；任何 engine failure 都不能伪装成 task PASS。

常规 selftest 使用 fake Archify 验证错误矩阵和公共软件链，不能冒充外部引擎验收。`selftests/run_archify_e2e.py` 是独立 opt-in runner，用于五种固定中型 Typed IR 的 delivery/export/visual-check、architecture compare 与 stable-ID patch 的真实 Archify evidence；`selftests/run_agent_forward_smoke.py --live-agent-smoke` 则从自然语言和公开 Wizard 指令开始验证登录 Agent，二者不能互相替代。

Wave D3 已用 Archify 2.16 真实验证五类 deliver + receipt-bound SVG/PNG export + visual-check、architecture compare 和 stable-ID patch 闭环；稳定摘要位于仓库根 `docs/architecture/archify-diagram-e2e-evidence.md`，五类 SVG/PNG 复核投影位于 `docs/architecture/wave-d3-diagram-review/`。十项 automated objective 已通过，但 `visualReview` 仍为 `pending`、`human_review_status` 为 `not_performed`，这些 engine evidence 没有任务完成权限。
