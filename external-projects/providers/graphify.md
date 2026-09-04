# Graphify 接入说明

Graphify 是外部能力提供方（Provider，即受内部适配器约束的候选信息提取工具），不是 Wuyong 的权威数据源，也不替代 `wuyong-code-map`。

## 固定身份

- `official_source`: `https://github.com/Graphify-Labs/graphify`
- `provider_type`: 多来源知识图谱候选提取
- `locked_version`: `0.9.53`
- `source_revision`: 标签 `v0.9.53`，提交 `33362d969292b57eda82f3fbd9eb5f3f5bc9bbc2`，Git 树 `55acb66aca63a1b64e0fd0ad9a79682dfeb8a860`
- `license`: Apache-2.0；上游还随包保留 `LICENSE-MIT` 与 `NOTICE`
- `runtime_requirement`: Python `>=3.10`
- `distribution`: PyPI 包 `graphifyy`，命令行入口名为 `graphify`
- `adapter`: `provider.graphify`，适配器版本 `1.0.0`

2026-09-04 审计的本地只读检出位于 `D:\workspace\opensource\graphify`，分支为 `v8`，工作区干净，`HEAD` 与固定标签提交一致。发布轮文件的 SHA-256 为 `900348aa7c41ef31c0581a8c2e0ca9f0b6a81f1e5bc6ef2184cce697e5342e3f`。

## 采用范围

- `capabilities`: 代码、Markdown、PDF、Office 文件和中文资料的候选提取，以及 community、path、explain、query 等有界查询能力。
- `installation_method`: 安装器把固定轮文件装入 Provider 独立 Python 环境，并使用仓库维护的冻结 `uv.lock` 安装固定发布版的完整核心依赖及 `pdf`、`office`、`chinese` 三组附加依赖。`jieba` `0.42.1` 只发布源码包，其隔离构建需要 `setuptools>=40.8.0`；因此安装依赖中另外固定 `setuptools==82.0.1` 及其 `py3-none-any` 轮文件，离线缓存必须包含该轮文件。该依赖范围由标签 `v0.9.53` 的 `pyproject.toml` 审计并按离线构建要求补充，不包含 video、云模型、外部数据库、watch 或 MCP 服务附加项。项目清单 SHA-256 为 `1ca34b2d10992e2b8737c6ce9f89fdcdae8651e63d0b69bd5ab22108aef49617`，冻结锁 SHA-256 为 `879102de332d0fedd6f8f114aedcd4da904e0bd2deb045fe6eb1342bf02881bf`，构建轮文件 SHA-256 为 `a59e362652f08dcd477c78bb6e7bd9d80a7995bc73ce773050228a348ce2e5bb`。
- `runtime_network_policy`: 默认离线。代码提取不得调用云模型；文档语义提取只有在 Wizard 请求另行允许模型后端时才可进行，并须准确记录网络执行方式。
- `background_policy`: 禁止 watch、MCP（模型上下文协议，一种工具调用接口）服务或其他常驻进程。
- `state_paths`: 原始输出和临时状态进入当前任务的 Provider 产物目录；只有请求明确允许时才可写工作区输出。
- `candidate_only_boundary`: `EXTRACTED` 仍是候选；`INFERRED` 最高为 `possible` 或 `review_required`；`AMBIGUOUS` 必须保留为未解析身份。节点 ID、community 和置信度不得直接进入 Code Map 或 Business Map。

## 禁止行为与更新

- `forbidden_upstream_install_actions`: 不执行 `graphify install`，不安装上游 Skill、Hook、MCP 配置、watch 或外部数据库，也不使用全局 pip、pipx 或 `uv tool` 安装。
- `update_process`: `check-upstream` 只报告候选。只有候选准备、兼容性测试和激活全部成功后才能更新 active lock；普通任务不联网检查或升级。
- `rollback_process`: 保留旧 Provider bundle 和运行清单，直到 Skills 安装及交叉核对成功；失败时恢复旧组合。
- `known_limitations`: 代码场景可以完全本地运行；文档、PDF 与 Office 的语义关联可能需要经明确允许的模型后端。Graphify 的关系只能帮助排序和复核，不能证明业务规则或缺陷成立。
