# code-review-graph 接入说明

code-review-graph 是外部能力提供方（Provider，即生成审查候选而不决定最终结论的工具）。它主要分析差异影响；精确符号读取由 CodeGraph 补充，最终结论仍由 Wuyong 的代码审查与验证能力决定。

## 固定身份

- `official_source`: `https://github.com/tirth8205/code-review-graph`
- `provider_type`: 代码差异和影响候选分析
- `locked_version`: `2.3.8`
- `source_revision`: 标签 `v2.3.8`，提交 `2c6dae32643572ee528eb9b77dbcc17f58f3a8c9`，Git 树 `d48e35e6a82ad184b4f0b4b28594cf8b9db59d8e`
- `license`: MIT
- `runtime_requirement`: Python `>=3.10`
- `distribution`: PyPI 包与命令行入口均为 `code-review-graph`
- `adapter`: `provider.code-review-graph`，适配器版本 `1.0.0`

2026-09-04 审计的本地只读检出位于 `D:\workspace\opensource\code-review-graph`，分支为 `main`，工作区干净，`HEAD` 为 `b58668751ab0c7670c078cf7cbd4d1f5b8e54f81`。该开发提交领先固定发布版，因此 active lock 保留已发布标签而不自动追随 `main`。发布轮文件的 SHA-256 为 `013ae3c119cc7de337f9e88fe36daef82e2d4def942a014edcf97f126e208547`。

## 采用范围

- `capabilities`: 建立或更新结构图、变化检测、差异影响、受影响流程候选、最小审查上下文、测试缺口候选和架构概览候选。
- `installation_method`: 安装器把固定轮文件及标签 `v2.3.8` 声明的完整核心依赖装入独立 Python 环境，不选择 embeddings、communities、wiki 等附加依赖。上游核心依赖本身包含 `mcp`、`fastmcp` 与 `watchdog` 库，但安装器不会创建 MCP 配置、启动 watch/daemon、安装 Hook 或注册常驻服务。仓库维护的项目清单 SHA-256 为 `19e868aaf4b2c3fbac50e02564fad72d3246ea03ecc9f1fe4e8fe1ae6742832c`，冻结 `uv.lock` SHA-256 为 `1f352dc55da15ce584069076b0a7915dd4f4d14a2da1a233cd2165825a1349a9`。
- `runtime_network_policy`: 离线；不启用云端向量嵌入。
- `background_policy`: 禁止 MCP 服务、`crg-daemon`、watch、Hook 和任何常驻进程。
- `state_paths`: 适配器把 `CRG_DATA_DIR` 指向当前任务的 Provider 产物目录，不使用用户全局状态。
- `candidate_only_boundary`: affected function、affected flow、test gap、risk score 和 minimal context 都先进入 Review Candidate；Provider 结果最多提升到 `candidate` 或 `likely`。

## 禁止行为与更新

- `forbidden_upstream_install_actions`: 不执行平台安装、MCP 配置、Hook、watch 或 daemon 安装，不使用全局 pip、pipx 或 `uv tool` 安装。
- `update_process`: 上游检查与正式采用分离；只有候选准备、兼容性测试和激活完整成功后才改 active lock。
- `rollback_process`: Skills 或最终交叉核对失败时，恢复旧 Provider bundle、运行清单和 Skills；保留有界失败回执。
- `known_limitations`: 结构图覆盖不等于逐行语义审查；风险分数只用于候选排序；未绑定当前代码修订的索引必须标为过期。
