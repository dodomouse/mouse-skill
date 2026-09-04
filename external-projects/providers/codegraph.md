# CodeGraph 接入说明

CodeGraph 是外部能力提供方（Provider，即通过受控短进程提供精确代码导航的工具）。它为差异审查和代码业务关联补充符号、位置与调用链，不替代 Code Map。

## 固定身份

- `official_source`: `https://github.com/colbymchenry/codegraph`
- `provider_type`: 精确代码导航与影响查询
- `locked_version`: `1.6.0`
- `source_revision`: 标签 `v1.6.0`，提交 `dfccdf62547fcd76d343344d823a0e1998d3a89f`，Git 树 `4a36601f14aa50973dfa6350a666f7d1e706cc0c`
- `license`: MIT
- `runtime_requirement`: Node.js `>=20 <25`
- `distribution`: npm 包 `@colbymchenry/codegraph`，命令行入口为 `codegraph`
- `adapter`: `provider.codegraph`，适配器版本 `1.0.0`

2026-09-04 审计的本地只读检出位于 `D:\workspace\opensource\codegraph`，分支为 `main`，工作区干净，`HEAD` 为 `b9ca4b7981116909900368cc1686a1074cd4d4c1`。该开发提交领先固定发布版，因此 active lock 保留 `v1.6.0`。标签内的 `scripts/pack-npm.sh` 会生成发布包装器；因此冻结锁以 npm 发布包的 `npm-shim.js` 和六个平台可选依赖为准，不把源码根的 package lock 冒充发布依赖。npm 注册表完整性为 `sha512-nCN40MqmYxF7gH1QTKqlxJ1d2mzwhw3fzSdGV2wjnQKsymjM3JZnH/5rpGqhBkcUEom0qWq0WjDRvOZh2t8mFA==`。

## 采用范围

- `capabilities`: symbol search、node source、callers、callees、impact、explore、file structure 和 status；这些能力分别用于精确定位符号、读取实现、查看调用关系和核对索引状态。
- `installation_method`: 安装器从固定 npm artifact 安装到 mouse-skill 管理的本地 prefix，禁用不需要的软件包脚本，并通过绝对路径调用受管入口；不得全局安装。
- `runtime_network_policy`: 离线；适配器设置 `CODEGRAPH_NO_DOWNLOAD=1`，禁止发布包装器在平台包缺失时自行联网修复，并明确禁用遥测和更新检查。
- `background_policy`: 禁止共享 daemon、watch、HTTP 服务或其他常驻进程，只使用受控短生命周期进程。
- `state_paths`: 项目索引遵守上游 `CODEGRAPH_DIR` 的单目录段限制，目录必须属于任务允许范围并在回执中记录；不得依赖用户目录中的共享 daemon 状态。
- `candidate_only_boundary`: CodeGraph 位置和调用关系是实现侧观察；它不能证明业务本来应如此，也不能把影响候选或缺陷候选直接提升为已验证。

## 禁止行为与更新

- `forbidden_upstream_install_actions`: 不执行 `codegraph install`、`codegraph upgrade`、`codegraph daemon start`，不修改 Agent 配置、PATH 或 shell profile，也不执行全局 `npm install -g`。
- `update_process`: 只读检查候选版本不会改 active lock；候选准备和兼容性测试成功后才允许显式激活。
- `rollback_process`: 新 Provider 与 Skills 必须作为一致组合交付；后续失败时恢复旧本地 prefix、运行清单和 Skills。
- `known_limitations`: 上游项目状态目录只能由单个目录名选择，不能直接指向任意绝对路径；因此适配器必须同时核对工作区根、目录名和实际写入。当前操作系统与架构对应的平台可选依赖必须已存在于冻结安装树，缺失时直接报告不可用，不允许运行时下载。上游默认遥测行为不符合本仓库要求，运行适配器必须明确禁用。
