# code-review-graph 接入说明

code-review-graph 是外部能力提供方（Provider，即生成审查候选而不决定最终结论的工具）。它主要分析差异影响；精确符号读取由 CodeGraph 补充，最终结论仍由 Wuyong 的代码审查与验证能力决定。

## 固定身份

- `official_source`: `https://github.com/tirth8205/code-review-graph`
- `provider_type`: 代码差异和影响候选分析
- `locked_version`: `2.3.9`
- `source_revision`: 标签 `v2.3.9`，提交 `343ab7cea29d47a3e805381e09f8243a43d43d88`，Git 树 `051c7ed1bb58ab33f34c4f37a808c9117fe08b15`
- `license`: MIT
- `runtime_requirement`: Python `>=3.10`
- `distribution`: PyPI 包与命令行入口均为 `code-review-graph`
- `adapter`: `provider.code-review-graph`，适配器版本 `1.1.0`

2026-10-08 从官方 Git 标签核对提交、完整树和上游清单，再核对 PyPI 轮文件 SHA-256 `sha256:908500a23f23fe05566090a2e5fce95f7f177d054090a355b46367546db5d910`。只采用正式发布标签，不追随默认分支。

2026-11-05 补充固定离线构建依赖。macOS arm64 的 Python 3.14 需要从固定
`watchdog==6.0.0` 源码包构建扩展。其 SHA-256 为
`9ddf7c82fda3ae8e24decda1338ede66e1c99883db93711d8fb941eaa2d8c282`。

该源码包没有声明 `[build-system]`，使用 setuptools，且未声明 `setup_requires`。
固定 `setuptools==82.0.1` 轮文件即可完成离线构建；轮文件 SHA-256 为
`a59e362652f08dcd477c78bb6e7bd9d80a7995bc73ce773050228a348ce2e5bb`。
该版本已包含 wheel 构建能力，无须另取未固定的构建依赖。
本机已验证离线构建和原生模块导入；其他平台的构建执行仍为 `unverified`。
构建仍需要宿主提供 C 编译器和 macOS SDK。

## 采用范围

- `capabilities`: 建立或更新结构图、变化检测、差异影响、受影响流程候选、最小审查上下文、测试缺口候选和架构概览候选。
- `installation_method`: 安装器把固定轮文件及标签 `v2.3.9` 声明的完整核心依赖装入独立 Python 环境，不选择 embeddings、communities、wiki 等附加依赖。上游核心依赖本身包含 `mcp`、`fastmcp` 与 `watchdog` 库，但安装器不会创建 MCP 配置、启动 watch/daemon、安装 Hook 或注册常驻服务。仓库维护的项目清单 SHA-256 为 `c6ce3661f63baae9b9e3d309dabe5e2c45692e1db74a7562ffc2b26dc9e6c3c8`，冻结 `uv.lock` SHA-256 为 `a30cb9f00432ca8ddf67ff31ca5f4b581925bbb698a59cf6e80e7e38ea51396a`。
- `build_completion`: `build` 与 `update` 通过受管解释器调用上游 CLI 使用的 `build_or_update_graph`，保留完整后处理并返回上游原始 JSON。`partial`、`error`、解析失败及未完成的后处理均得到 `invalid-output` / `unknown` 回执，不生成当前索引标记；普通可选功能警告不会误报失败。其他查询保留原生命令行。
- `runtime_network_policy`: 离线；不启用云端向量嵌入。
- `background_policy`: 禁止 MCP 服务、`crg-daemon`、watch、Hook 和任何常驻进程。
- `state_paths`: 适配器把 `CRG_DATA_DIR` 指向当前任务的 Provider 产物目录，不使用用户全局状态。
- `candidate_only_boundary`: affected function、affected flow、test gap、risk score 和 minimal context 都先进入 Review Candidate；Provider 结果最多提升到 `candidate` 或 `likely`。

## 禁止行为与更新

- `forbidden_upstream_install_actions`: 不执行平台安装、MCP 配置、Hook、watch 或 daemon 安装，不使用全局 pip、pipx 或 `uv tool` 安装。
- `update_process`: 上游检查与正式采用分离；只有候选准备、兼容性测试和激活完整成功后才改 active lock。
- `rollback_process`: Skills 或最终交叉核对失败时，恢复旧 Provider bundle、运行清单和 Skills；保留有界失败回执。
- `known_limitations`: 结构图覆盖不等于逐行语义审查；风险分数只用于候选排序；未绑定当前代码修订的索引必须标为过期。
