# Graphify 接入说明

Graphify 是外部能力提供方（Provider，即受内部适配器约束的候选信息提取工具），不是 Wuyong 的权威数据源，也不替代 `wuyong-code-map`。

## 固定身份

- `official_source`: `https://github.com/Graphify-Labs/graphify`
- `provider_type`: 多来源知识图谱候选提取
- `locked_version`: `0.9.106`
- `source_revision`: 标签 `v0.9.106`，提交 `35d1d2038b9e9d470f117bf8f2473d415b5f5358`，Git 树 `e5c80479207bc3cf1cce6ef7e9bbda8e7fb5e96d`
- `license`: Apache-2.0；上游发布包还保留 `LICENSE-MIT` 与 `NOTICE`
- `runtime_requirement`: Python `>=3.10,<3.15`
- `distribution`: PyPI 包 `graphifyy`，命令行入口为 `graphify`
- `adapter`: `provider.graphify`，适配器版本 `1.1.3`

2026-11-11 核对[正式发布](https://github.com/Graphify-Labs/graphify/releases/tag/v0.9.106)、带注释标签指向的实际提交与完整 Git 树。
[PyPI 发布包](https://pypi.org/project/graphifyy/0.9.106/)为 1,935,159 字节，SHA-256 为 `47fec4c527ffcc537cef289073d7c592ae8c1d803fddc5399069f2922cf286c7`。
轮文件中的 `LICENSE`、`LICENSE-MIT` 与 `NOTICE` 均已逐字节核对固定标签来源。

此版本把 Python 上限收紧为 `<3.15`，避免安装器选择尚无所需 tree-sitter 轮文件的 Python 3.15。
PDF 依赖下限提高到 `pypdf>=6.21.4`；本地冻结锁采用上游同版锁定的 `6.21.4`，保留其余已有依赖版本。
本地兼容项 `setuptools==82.0.1` 仍供旧 Python 的 `jieba` 使用；安装固定轮文件，不构建 Graphify 源码。
本次运行包共有 68 个文件发生变化，包含语言关系解析、Markdown、缓存及 CLI；变化清单与发布身份材料保存在
`codex_artifact/upstream-update-20261111/graphify/`，未执行上游安装、Hook、watch 或云服务入口。

macOS arm64、Python 3.14.6 已通过正式 Provider Manager 的冻结依赖安装、版本/帮助握手和代码提取，产生 4 个代码节点。
同一隔离环境通过正式文档桥接入口处理 2 个 Markdown 与 1 个中文 PDF，产生 11 个节点、9 条边，保留行号/页码和来源摘要，输入文件未改变。
所有验证命令退出 `0`，输出完整，无超时或残留后台进程。其他平台原生执行为 `unverified`。

## 能力与安装

- `required_offline_capability`: 代码结构提取、Markdown 结构提取、PDF 文本提取、来源定位和候选包生成。
- `optional_capability`: 模型辅助语义增强和 Office 扩展处理。两者都需要上层任务另行授权并按能力选择，均不属于标准离线验收；Office 使用随受管环境安装的本地解析依赖并保持离线，只有模型增强需要另行授权网络和模型后端。
- `installation_method`: 安装器把固定发布轮文件装入独立 Python 环境，并用仓库维护的 `uv.lock` 以冻结模式安装 `pdf`、`office`、`chinese` 附加依赖。不会安装 video、云模型、外部数据库、watch 或 MCP 服务依赖。
- `runtime_network_policy`: 默认离线。必需文档路径只调用 Graphify 的本地 Markdown 提取器和 PDF 文本读取器，可选 Office 处理也必须保持离线；只有模型辅助语义增强可以在上层任务另行授权后使用网络和模型后端。回执如实记录为进程配置级离线约束，不声称内核级断网。
- `background_policy`: 禁止 watch、MCP（模型上下文协议，一种工具调用接口）服务和其他常驻进程。
- `state_paths`: 原始输出与临时状态进入当前任务的 Provider 产物目录。
- `candidate_only_boundary`: `EXTRACTED` 仍然只是候选；`INFERRED` 的结论上限为 `possible` 或 `review_required`；`AMBIGUOUS` 必须保留为未解析身份。节点 ID、community 和置信度不得直接进入 Code Map 或 Business Map。

## 禁止行为与更新

- `forbidden_upstream_install_actions`: 不执行 `graphify install`，不安装上游 Skill、Hook、MCP 配置、watch 或外部数据库，也不使用全局 pip、pipx 或 `uv tool` 安装。
- `update_process`: `check-upstream` 只报告候选。只有候选准备、兼容性测试和激活全部成功后才能更新 active lock；普通任务不联网检查或升级。
- `rollback_process`: 保留旧 Provider 组合和运行清单，直到 Skills 安装及交叉核对成功；失败时恢复旧组合。
- `known_limitations`: Graphify 0.9.106 的 `--code-only` 会明确跳过文档和 PDF；标准离线文档路径因此经受审查的适配器调用其本地库能力。Office 是可选的本地解析能力，不属于当前标准离线验收；跨文档语义推理仍需另行授权网络和模型后端，不能伪装成离线能力。
