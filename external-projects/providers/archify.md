# Archify 接入说明

Archify 是外部能力提供方（Provider，即接收可信图形投影并完成校验和交付的引擎）。它由内部 Diagram Designer 调用，不是公开 Skill，也不判断图中事实是否正确。

## 固定身份

- `official_source`: `https://github.com/tt-a1i/archify`
- `provider_type`: 类型化图形校验与交付
- `locked_version`: `3.2.0`
- `source_revision`: 版本基线 `v3.2.0` 的后续固定提交 `7e45f36c66de1254d5ad6ba1d878f6499ea269fd`，Git 树 `960efa12926bbe4bba96855629d72240f1c3b5c4`
- `license`: Apache-2.0
- `runtime_requirement`: Node.js `>=18`；标准 Provider 组采用 Node.js `>=20 <25`，同时满足 CodeGraph
- `distribution`: 固定 GitHub 提交归档；包身份位于 `archify/package.json`，命令行入口为 `archify/bin/archify.mjs`
- `adapter`: `provider.archify`，适配器版本 `1.1.0`

2026-11-11 核对[固定修订](https://github.com/tt-a1i/archify/commit/7e45f36c66de1254d5ad6ba1d878f6499ea269fd)，包版本仍为 `3.2.0`。
固定提交 ZIP 为 53,530,554 字节，SHA-256 为 `01c44aba6cab90e333bc3b4c09ec130e401eef79a7bfc670bf3561e94785f0b7`。
1,189 个文件、150 个目录和 104,327,730 字节源码均与 Git blob 身份一致。
本轮上游将根目录和运行包许可证改为 Apache-2.0；完整源码、许可证及声明均原样保留。
运行时没有生产 npm 依赖；开发依赖由原样 `archify/package-lock.json` 固定。

## 采用范围

- `capabilities`: guide、validate、deliver、visual-check 和 compare；图形类型包括 architecture、workflow、sequence、dataflow、lifecycle，架构差异采用 Before / Delta / After。
- `installation_method`: 安装器下载固定提交归档，在事务临时目录核对路径、链接、文件集合、总大小、包身份和入口后认领受管运行目录；不调用上游 Skill 安装逻辑。
- `runtime_network_policy`: 运行时离线，固定设置 `ARCHIFY_UPDATE_CHECK_DISABLED=1`。3.2.0 的 `deliver` 默认会启动更新检查；禁用后在启动子进程和读取缓存前返回 `update.reason=disabled`，不执行上游更新检查。
- `background_policy`: 禁止后台服务和自动打开浏览器；需要视觉检查时只使用仓库允许的既有浏览器通道。
- `state_paths`: Provider 运行树只读；Typed IR（类型化中间表示，即图形的结构化输入）、HTML、图片和检查回执进入当前任务的产物目录。
- `candidate_only_boundary`: Archify 只表达 Code Map、Business Map、Architecture 或 Review delta 已提供的可信投影；图形生成成功不证明缺陷存在、变更安全、影响必然发生或代码可以合并。
- `adapter_contract`: `doctor` 使用无参数文本握手；`guide` 的场景匹配置信度保留为场景建议，不当作代码证据的置信度。五类图形的 `validate`、`deliver` 和架构 `compare` 使用上游 JSON 回执。
- `output_contract`: CLI 交付 HTML，页面包含 SVG；独立 SVG、PNG、JPEG、WebP 和 WebM 导出由页面中的浏览器功能提供，不能把 CLI 成功冒充浏览器导出验证。

## 兼容、禁止行为与更新

- `forbidden_upstream_install_actions`: 不执行 `npx skills add`、`npx skills use`、上游 Skill 安装、自更新或全局 npm 安装。
- `update_process`: 普通安装与普通 Wizard 任务不追随 `main`。只读检查、候选准备、兼容性测试和激活必须分开完成。
- `rollback_process`: 保留旧 Provider bundle 和 `.wuyong-third-party/archify` 运行清单，直到 Skills 与交叉核对成功；失败时恢复旧组合。
- `known_limitations`: `visual-check` 需要可用的 Chrome 或 Chromium；缺少浏览器时必须如实报告未验证。新解析器至少一个兼容周期内继续识别旧 `.wuyong-third-party/archify`，但不得同时维护两份未受管复制。`install_archify_companion.py` 只为旧调用方核对已经提交的完整五 Provider 组合，不再执行单 Provider 安装。

完整快照通过 `python3 -B scripts/update_archify_snapshot.py sync --ref <固定提交>` 升级，随后执行 `verify --format json`。GitHub API 限流时，可显式增加 `--source-git <本地 Git 对象库>`：升级器只读已提交对象取得完整树身份，仍下载官方固定提交归档并逐文件验证；不读取工作区未提交改动，不创建分支或引用，也不把本地未验证签名标为 GitHub 已验证。当前快照校验接受既有 2.x 兼容区间和已核对的 3.0.1、3.1.0、3.2.0，未来稳定版需要重新审计。

既有上游能力包含 ERD、Class、Tree、Timeline 和 Waterfall。原生核心测试已覆盖十类图形；本仓库 Provider 合同仍只登记原有五类，新增类型尚未接入自动路由。默认 Live 动画及布局变化来自上游，浏览器导出和视觉质量需另行验证。

3.2.0 还增加 `explainer`。本轮只更新已接入命令的兼容性，不将该命令加入自动路由。
macOS arm64 的 doctor、validate、deliver 和 provenance check 已运行；其他平台与浏览器视觉质量为 `unverified`。
