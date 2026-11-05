# 外部应用上游核对：2026-11-05

核对来源为官方 GitHub API、正式发布记录和固定提交。本文件记录仓库来源与采用判断。
本机已安装工具的版本不在本次写入范围。
实际采用版本以 [上游审计清单](../external-projects/upstream-version-audit.json) 和各 Lock 为准。

## 现役依赖与概念来源

| 仓库 | 本工程原固定值 | 官方发布或当前提交 | 判断 |
| --- | --- | --- | --- |
| [HKUDS/CLI-Anything](https://github.com/HKUDS/CLI-Anything) | `v0.4.0` | [v0.4.0](https://github.com/HKUDS/CLI-Anything/releases/tag/v0.4.0)，2026-06-25T15:17:49Z | 无新正式发布；保留固定身份。 |
| [xerj-org/xerj](https://github.com/xerj-org/xerj) | `v1.0.0-rc.96` | [v1.0.0-rc.100](https://github.com/xerj-org/xerj/releases/tag/v1.0.0-rc.100)，2026-10-27T14:49:15Z | 已更新锁定版本；六平台摘要与本机真实检索通过。名称仍含 RC。 |
| [cathrynlavery/diagram-design](https://github.com/cathrynlavery/diagram-design) | `2.6.141` / `f24d98b…` | [f24d98b05e2d7a5e68c2dedfe46e5b7173f50118](https://github.com/cathrynlavery/diagram-design/commit/f24d98b05e2d7a5e68c2dedfe46e5b7173f50118)，2026-11-03T18:31:41Z | 当前提交未变；无 GitHub 标签或正式发布。 |
| [multimodal-art-projection/TACO](https://github.com/multimodal-art-projection/TACO) | `2b048988…` | [2b048988e77ea67e6165450c97ebe66ce23a033f](https://github.com/multimodal-art-projection/TACO/commit/2b048988e77ea67e6165450c97ebe66ce23a033f)，2026-04-23T17:44:58Z | 无更新；无 GitHub 标签或正式发布。 |
| [rtk-ai/rtk](https://github.com/rtk-ai/rtk) | 原始概念审计 `55f998d…`；前次发布检查 `v1.0.0` | [v1.1.0](https://github.com/rtk-ai/rtk/releases/tag/v1.1.0)，2026-10-25T18:00:11Z | 刷新概念审计；本工程没有 RTK 可执行依赖。 |

固定提交身份：

| 来源 | 发布提交 | Git 树 | 检查时默认分支提交 |
| --- | --- | --- | --- |
| CLI-Anything `v0.4.0` | `dc7392489222dbcc520817609290755d6dd8b0bb` | `1419544acac198fe8f5d4bffea753b8a60a02bc2` | `main`: `34f519533bc175d2fe287ab8316b0dd99bb9cc43`，2026-09-22T02:01:28Z |
| XERJ `v1.0.0-rc.100` | `682d7ce072c644239cfa13ca1a9ca9a0e45d794b` | `a23af365bbf45b9512c6634b66df52744c60bf12` | `main`: `29bbdc6151389633cd9a202b6b2b50ae4edfb9aa`，2026-11-05T02:00:58Z |
| Diagram Design | `f24d98b05e2d7a5e68c2dedfe46e5b7173f50118` | `cac2196f2cb22e31811a3251cf92caced840ad69` | 与本工程固定提交相同 |
| TACO | `2b048988e77ea67e6165450c97ebe66ce23a033f` | `79454346d852b340697d478c6fd57098f2b26b08` | 与原始概念审计相同 |
| RTK `v1.1.0` | `753a3b0e939f2e4490fc24e3a1984010f40a103c` | `46bf15ae94050e7edad7e148891a2d60b2e9040e` | `develop`: `690616d41279db8a7cafb3d230bf01d2b29ec935`，2026-11-05T00:36:11Z |

[CLI-Anything 发布后差异](https://github.com/HKUDS/CLI-Anything/compare/v0.4.0...34f519533bc175d2fe287ab8316b0dd99bb9cc43)有 48 个提交。
`codex-skill/` 没有文件变化。新增应用 harness 和其他宿主集成不改变当前 Codex 安装身份。

[XERJ 发布差异](https://github.com/xerj-org/xerj/compare/v1.0.0-rc.96...v1.0.0-rc.100)有 570 个提交。
发布说明涉及索引内存界限、遗留索引清理和冷查询延迟。
这些是上游自述。六平台归档身份与本机运行结果须分别验证。
本工程继续使用词法检索与短生命周期进程。
MCP、分享、远程语料、神经模型和自更新仍不采用。

上述五个项目的 GitHub 许可证元数据分别为 Apache-2.0、Apache-2.0、MIT、Apache-2.0、Apache-2.0。
许可证身份核对不等于跨平台运行验收。

## RTK 短 Claim 与采用判断

[v1.0.0 到 v1.1.0](https://github.com/rtk-ai/rtk/compare/v1.0.0...v1.1.0)有 198 个提交。
本次仅吸收可核对的设计提醒，继续遵守原有 no-vendor 边界。

| 上游短 Claim | 来源 | 本地判断 |
| --- | --- | --- |
| Pytest 压缩应保留错误行、失败位置和 setup 错误摘要。 | v1.1.0 发布说明，`#4714`、`#4466` | 现有 `pytest_parser.py` 已收集 `E   `、断言和位置，并保留错误状态。本次无须复制上游过滤器。 |
| 结构化工具输出不能被通用文本压缩破坏。 | v1.1.0 发布说明，Ruff graph JSON、JSON keys-only 修复 | 继续使用本地 JSON/NDJSON 解析与原始产物链接。新增工具类型须有本地用例。 |
| Hook、shell 包装和配置更新属于独立产品能力。 | v1.1.0 发布说明 | 不采用 Hook、遥测、自动改写和安装器。 |

上述判断来自源码阅读，未运行 RTK。本次不宣称获得上游性能收益。

## 人工可选来源

这些条目只在 `EXTERNAL_SKILLS.md` 保存用途或安装示例。
它们没有本工程版本 Lock，也不进入标准安装事务。
本次检查发布状态与仓库迁移，不安装或升级用户环境。
没有原固定版本的来源无法计算本工程升级差异。

| 来源 | 最新正式发布及日期（UTC） | 检查时默认分支提交 | 采用判断 |
| --- | --- | --- | --- |
| [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) | [0.6.15](https://github.com/addyosmani/agent-skills/releases/tag/0.6.15)，2026-10-31T06:40:31Z | `301b02b12bff98e4688e6984af6556802322bbde`，2026-11-01 | 更新来源说明；该标签含 25 项 Skill。 |
| [multica-ai/multica](https://github.com/multica-ai/multica) | [v0.8.0](https://github.com/multica-ai/multica/releases/tag/v0.8.0)，2026-11-03T10:30:52Z | `3a0fed59f52b600ebbce1117b65c87f7d13ca492`，2026-11-04 | 仅记录发布。许可证分类为 `unknown`；GitHub 返回 `NOASSERTION`。 |
| [vercel-labs/agent-browser](https://github.com/vercel-labs/agent-browser) | [v0.41.2](https://github.com/vercel-labs/agent-browser/releases/tag/v0.41.2)，2026-11-03T23:46:27Z | `b585af5b2c8835363903024cbefbf43d31647945`，2026-11-05 | 人工可选来源。 |
| [vercel-labs/skills](https://github.com/vercel-labs/skills) | [v1.7.6](https://github.com/vercel-labs/skills/releases/tag/v1.7.6)，2026-11-03T00:14:36Z | `e80e8255bb89ce3288edc34d6cead20cbb7cc521`，2026-11-05 | 人工可选来源。 |
| [openclaw/openclaw](https://github.com/openclaw/openclaw) | [v2026.10.10](https://github.com/openclaw/openclaw/releases/tag/v2026.10.10)，2026-11-03T03:22:35Z | `79d467a82ca886ee9a9051b8cb155d401ef134c0`，2026-11-05 | 原 `steipete/clawdis` 已重定向至此；标签内有 `skills/summarize` 与 `skills/tmux`。 |
| [anthropics/skills](https://github.com/anthropics/skills) | 无 GitHub 正式发布 | `ca45fc496a3436251f191354091d557da31c15b5`，2026-10-28 | 人工可选来源；按各 Skill 许可证核对。 |
| [googleworkspace/cli](https://github.com/googleworkspace/cli) | [v0.22.5](https://github.com/googleworkspace/cli/releases/tag/v0.22.5)，2026-03-31T18:53:24Z | `cd3697e07eb520056dcf142d0c7439bbb9ba32e9`，2026-10-30 | 人工可选来源。 |
| `supercent-io/skills-template` | 公开 API 返回 `404` | `unverified` | 原重构、变更记录和测试策略来源不可达；暂停安装示例。 |
| [tavily-ai/skills](https://github.com/tavily-ai/skills) | [v2.1.0](https://github.com/tavily-ai/skills/releases/tag/v2.1.0)，2026-11-02T20:44:18Z | `b282c623b12b3c58fd279ed072f7e67b693e4654`，2026-11-02 | 人工可选来源。 |
| [github/awesome-copilot](https://github.com/github/awesome-copilot) | 无 GitHub 正式发布 | `e9281af1a4b3b8624b882d59e829d2cbf9fb0d72`，2026-11-04 | 人工备选来源。 |
| [wshobson/agents](https://github.com/wshobson/agents) | 无 GitHub 正式发布 | `7e2fb559cf4b824b27f1fec49fe88f7511066d26`，2026-10-30 | 人工备选来源。 |
| [199-biotechnologies/claude-deep-research-skill](https://github.com/199-biotechnologies/claude-deep-research-skill) | 无 GitHub 正式发布 | `f2f2c0fa4e7617ca84c86b63f4bb40f77a746933`，2026-04-11 | 人工备选来源。 |
| [pskoett/self-improving-agent](https://github.com/pskoett/self-improving-agent) | 无 GitHub 正式发布 | `e958afb5bf697c7d22898f9bba53406e2e3261bd`，2026-10-22 | `peterskoett/…` 已重定向；仅历史 correction proposal 来源。 |
| [jwilger/agent-skills](https://github.com/jwilger/agent-skills) | 无 GitHub 正式发布 | `e2f5e19add7de48e750b3116ceaaf344f2ac1628`，2026-07-05 | 默认分支为 `forgejo/workflow-migration`；保留历史概念来源。 |

Multica 的 [v0.8.0 LICENSE](https://github.com/multica-ai/multica/blob/v0.8.0/LICENSE) 自称 Multica License。
文件含 Apache 正文及附加条件，不能在来源表中简写为 Apache-2.0 或 MIT。
本次不对许可范围作法律判断。

## 跳过与限制

- `obra/superpowers` 已明确退役。本次只确认本地退役记录，未重新检查或恢复其运行集成。
- `openclaw/skills` 镜像及仅有 ClawHub、Smithery、文章页面的条目，只保留历史来源链接。
- 人工可选来源的安装命令未执行，安装兼容性为 `unverified`。
- `404` 只证明当前公开 API 无法读取，不能证明仓库已删除。
- 本次不更新所有传递依赖，不修改外部账号、服务或用户安装目录。
- 默认分支仍可能继续变化。本文件固定检查时观察到的提交，不追随未发布提交。

## 本轮已集成更新

| 来源 | 仓库原版本 → 当前版本 | 采用内容 |
| --- | --- | --- |
| [Graphify](https://github.com/Graphify-Labs/graphify/releases/tag/v0.9.102) | `0.9.90 → 0.9.102` | 固定轮文件、完整载荷摘要、冻结依赖与文档桥接；不安装上游 Skill 或 Hook |
| [Archify](https://github.com/tt-a1i/archify/releases/tag/v3.2.0) | `3.1.0 → 3.2.0` | 完整源码快照、归档摘要、精确版本兼容；新增 `explainer` 不进入自动路由 |
| [Answer HTML](https://github.com/QingYunA/answer-me-with-html/releases/tag/v0.5.11) | `0.5.3 → 0.5.11` | 完整快照与原样分发 bundle；表格、flow 换行与脚本 CSP 摘要已验证 |
| [XERJ](https://github.com/xerj-org/xerj/releases/tag/v1.0.0-rc.100) | `rc.96 → rc.100` | 六平台归档和可执行文件摘要、Cargo 锁；保留现有词法检索与清理边界 |

CodeGraph `1.6.2`、code-review-graph `2.3.9` 和简明技术中文 `0.2` 无新正式发布。
前两项默认分支分别有 536 和 41 个未发布提交，本轮不启用。
Archify 的默认分支另有 27 个未发布提交。Answer HTML 在本轮发布新标签后已补到 `0.5.11`。

Understand Anything 正式版仍为 `v2.9.0`，观察分支新增 8 个提交。
已在本地复现相对导入漏项，并用原生 AST 代码修复。
模块身份保留相对目录，目标仍为未解析候选。
本轮无须修改 Business Map 的事实接纳规则。

上述 12 个现役来源及 14 个可选来源均已检查。
来源、固定提交和适用性以机器审计及对应采用记录为准。
本机平台为 macOS arm64；其他平台原生运行与浏览器视觉质量为 `unverified`。

Answer HTML 的浏览器交互、PNG/PDF 导出和音频功能为 `unverified`。
它们不进入本地适配器的默认命令范围。
