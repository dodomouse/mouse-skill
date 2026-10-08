# CodeGraph 接入说明

CodeGraph 是外部能力提供方（Provider，即通过受控短进程提供精确代码导航的工具）。它为差异审查和代码业务关联补充符号、位置与调用链，不替代 Code Map。

## 固定身份

- `official_source`: `https://github.com/colbymchenry/codegraph`
- `provider_type`: 精确代码导航与影响查询
- `locked_version`: `1.6.2`
- `source_revision`: 标签 `v1.6.2`，提交 `6560052a6f856855d3f71eee838fd66ccfa4285d`，Git 树 `5c7f77e98655a432bfcd9390624b427286114af6`
- `license`: MIT
- `runtime_requirement`: Node.js `>=20 <25`
- `distribution`: npm 包 `@colbymchenry/codegraph`，命令行入口为 `codegraph`
- `adapter`: `provider.codegraph`，适配器版本 `1.1.0`

2026-10-08 从官方仓库浅取固定发布标签，核对上述提交、Git 树与 MIT 许可证。标签内的 `scripts/pack-npm.sh` 生成发布包装器；冻结锁以 npm 发布包的 `package.json`、`npm-shim.js`、`npm-sdk.js` 和六个平台可选依赖为准，不把源码根的 package lock 当作发布依赖。发布包装器的 shim 与 SDK 和固定提交内的脚本逐字节一致，七个实际 npm tarball 均核对 SHA-512 SRI 与注册表 SHA-1。

包装器 `codegraph-1.6.2.tgz` 大小为 424466 字节，SHA-256 为 `80cb635659cdb21f25bb882331bc82e0180d42e80550186712e12ab0e04082ea`，npm 完整性为 `sha512-hODH/mGnCf3IUMs6rzktv/zbecJIKJfdZAYHZ9mqecb0G7ZkHaA8CZafDVnswANFEL1YFcG+lfAwc5SIXzUH6Q==`。六个平台版本均固定为 `1.6.2`，各自下载地址、操作系统、架构和 SRI 保存在 `external-projects/locks/codegraph/package-lock.json`。包装器和平台包均不声明生命周期脚本；安装仍强制 `npm ci --ignore-scripts --no-bin-links`。

此次在 macOS arm64 的隔离目录中完成离线冻结安装、版本/冒烟检查与真实索引查询，使用平台包自带的 Node 运行公开库 API。其他五个平台仅完成 artifact 身份和完整性检查，未在对应操作系统执行，不作为平台运行通过的证据。索引解析改进需要重建已有项目索引后生效。

适配器优先读取 1.6.2 查询响应中的 `definitions`，保留每个定义的节点 ID、调用位置和 `calls` / `imports` / `references` 关系类型；多定义匹配与截断状态作为候选证据的一部分报告。旧形状响应继续使用原有兼容分支。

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
