# Archify 接入说明

Archify 是外部能力提供方（Provider，即接收可信图形投影并完成校验和交付的引擎）。它由内部 Diagram Designer 调用，不是公开 Skill，也不判断图中事实是否正确。

## 固定身份

- `official_source`: `https://github.com/tt-a1i/archify`
- `provider_type`: 类型化图形校验与交付
- `locked_version`: `2.15.0`
- `source_revision`: 提交 `98648ce928d2bda5516ec85b699e0b1ae8530885`，Git 树 `3d189e19a6a80c310fe21341cd21ab95b2ca4c76`
- `license`: MIT
- `runtime_requirement`: Node.js `>=18`；标准 Provider 组采用 Node.js `>=20 <25`，同时满足 CodeGraph
- `distribution`: 固定 GitHub 提交归档；包身份位于 `archify/package.json`，命令行入口为 `archify/bin/archify.mjs`
- `adapter`: `provider.archify`，适配器版本 `1.0.0`

2026-09-04 审计的本地只读检出位于 `D:\workspace\opensource\archify`，分支为 `main`，工作区干净，`HEAD` 为 `06dd052602dd9a369e4d034e24faef0917b5a60c`。它属于 2.16.0 之后的开发线，不能替代仓库已经核对的 2.15.0 快照。固定 GitHub 归档大小为 15,602,572 字节，SHA-256 为 `452ca9623b4dca89ef3f4f2081fda3b63cffc699f87b8bc744badaac9ee449f0`；解包后仍按既有 432 个文件和 36,328,224 字节工作树身份核对。

## 采用范围

- `capabilities`: guide、validate、deliver、visual-check 和 compare；图形类型包括 architecture、workflow、sequence、dataflow、lifecycle，架构差异采用 Before / Delta / After。
- `installation_method`: 安装器下载固定提交归档，在事务临时目录核对路径、链接、文件集合、总大小、包身份和入口后认领受管运行目录；不调用上游 Skill 安装逻辑。
- `runtime_network_policy`: 运行时离线，不执行上游更新检查。
- `background_policy`: 禁止后台服务和自动打开浏览器；需要视觉检查时只使用仓库允许的既有浏览器通道。
- `state_paths`: Provider 运行树只读；Typed IR（类型化中间表示，即图形的结构化输入）、HTML、图片和检查回执进入当前任务的产物目录。
- `candidate_only_boundary`: Archify 只表达 Code Map、Business Map、Architecture 或 Review delta 已提供的可信投影；图形生成成功不证明缺陷存在、变更安全、影响必然发生或代码可以合并。

## 兼容、禁止行为与更新

- `forbidden_upstream_install_actions`: 不执行 `npx skills add`、`npx skills use`、上游 Skill 安装、自更新或全局 npm 安装。
- `update_process`: 普通安装与普通 Wizard 任务不追随 `main`。只读检查、候选准备、兼容性测试和激活必须分开完成。
- `rollback_process`: 保留旧 Provider bundle 和 `.wuyong-third-party/archify` 运行清单，直到 Skills 与交叉核对成功；失败时恢复旧组合。
- `known_limitations`: `visual-check` 需要可用的 Chrome 或 Chromium；缺少浏览器时必须如实报告未验证。新解析器至少一个兼容周期内继续识别旧 `.wuyong-third-party/archify`，但不得同时维护两份未受管复制。`install_archify_companion.py` 只为旧调用方核对已经提交的完整四 Provider 组合，不再执行单 Provider 安装。
