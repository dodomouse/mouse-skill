# Archify 受管运行与兼容边界

状态：2026-11-12 当前合同。

Archify 是 Diagram Designer（绘图模块）使用的图形校验与交付引擎。它不是公开 Skill，不负责判断代码、业务或架构事实是否正确，也不拥有 Wizard 的任务生命周期。标准安装、更新、恢复和运行身份核对都由统一 Provider Manager（外部能力安装管理器）处理。

## 固定运行身份

| 项目 | 当前值 |
| --- | --- |
| 官方仓库 | `https://github.com/tt-a1i/archify` |
| 激活版本 | `3.2.0` |
| 固定提交 | `7e45f36c66de1254d5ad6ba1d878f6499ea269fd` |
| Git 树 | `960efa12926bbe4bba96855629d72240f1c3b5c4` |
| 运行要求 | Node.js `>=18`；标准 Provider 组合统一采用 `>=20 <25` |
| 许可证 | Apache-2.0；过渡前的贡献保留 MIT 授权 |
| 适配器版本 | `1.1.0` |

精确 artifact、文件数量、总字节数、依赖锁和摘要值由 `external-projects/provider-lock.json` 与 `3rd-project/archify.upstream.json` 记录。仓库内 `3rd-project/archify` 完整快照在迁移期继续保留，用于离线审计和兼容回归；标准安装不会直接把它作为新的运行来源，也不会执行上游 Skill 安装器或自更新命令。

## 安装顺序

根安装器把 Archify 与 Graphify、code-review-graph、CodeGraph、xerj、Moli 放入同一 Provider 事务：

1. 在目标目录写入前检查运行时、路径预算、Catalog、Lock、兼容矩阵和事务占用情况。
2. 下载或从受控离线缓存读取固定 Archify 归档，在事务私有目录解包并逐文件核对。
3. 从事务目录运行 `doctor`、`validate` 和 `deliver` 小型检查。
4. 全部必需 Provider 通过后，原子提交同一运行组合。
5. 只有 Provider 正式位置再次握手成功后，才安装公开 Skill。
6. Skill 或最终交叉核对失败时，恢复本次事务前的 Provider 与 Skill 组合。

Archify 保持兼容受管位置 `<SkillInstallRoot>/.wuyong-third-party/archify`。运行清单与安装回执保存完整版本、提交、入口、解释器和文件摘要；目录名称本身不是身份依据。

## 运行位置解析

`run_bundled_archify.py` 是 Diagram Designer 调用 Archify 公共命令行接口的兼容入口。它通过 Provider Hub（内部运行库）按以下规则解析：

1. 优先读取同一 Skill 安装根中的 `provider-runtime.json` 与安装回执，并核对固定版本、提交、适配器、入口和解释器身份。
2. 兼容旧 `.wuyong-third-party/archify` 位置，但仍要求仓库审查过的身份记录和完整性核对。
3. 只有受管候选完全不存在时，才允许显式开发覆盖；覆盖必须带仓库审查过的审计回执，并通过相同的包名、版本、提交和入口核对。

解析器不搜索全局 `PATH`。发现半安装、清单缺失、回执不符、入口被替换或版本不一致时直接报告不可用；显式覆盖和全局安装都不能掩盖损坏的受管候选。

运行入口只转发受支持的 Archify 公共命令，并使用参数数组启动短生命周期进程。它会禁用更新检查，移除 `NODE_OPTIONS` 与 `NODE_PATH` 等可能改变运行身份的环境配置，并保留真实退出码。普通任务不会下载、安装、升级、启动 watch、daemon 或服务器。

## 旧入口兼容

`install_archify_companion.py` 继续接受既有 `skills_root`、`source`、`manifest` 和 `mode` 参数，但它只执行只读兼容核对：

- `source` 与 `manifest` 必须仍是仓库固定的旧参数值；自定义快照安装已经退役。
- `link` 与 `copy` 只作为兼容参数保留，不再触发单 Provider 复制或链接事务。
- 它要求全部必需 Provider 属于同一个已经提交的安装身份，并返回 Archify 的受管运行位置。
- 它不写入 Provider、Skill、用户配置或全局环境。

因此兼容入口不会形成第二套安装、锁、回退或回执实现。旧的快照 copy/link、仓库运行时优先和 PATH 回退测试已迁移为上述兼容合同测试。

## 能力与职责

| 能力 | 负责人 |
| --- | --- |
| 识别绘图意图、授权范围和最终任务状态 | Wizard 与 Verification（实际命令和测试验收能力） |
| current / target / delta 架构事实 | `wuyong-architecture` |
| 代码与业务投影 | Code Map 与 Business Map |
| Typed IR（类型化中间表示，即 Archify 接受的图形 JSON）构造与调用 | Diagram Designer |
| `guide`、`validate`、`deliver`、`visual-check`、`compare` | Archify 公共命令行接口 |
| 下载、安装、身份核对、回退和运行清单 | Provider Manager |

Archify 命令成功只说明对应图形操作完成，不能证明图中的关系正确、变更安全或整个任务完成。新图不允许在 Archify 失败后静默改用旧渲染器并声称成功。

## 更新与回退

上游检查与激活分离：

```powershell
py -3 scripts/provider_manager.py check-upstream --format json
py -3 scripts/provider_manager.py prepare-candidate --candidate-root <候选目录> --candidate-lock <候选锁文件> --format json
py -3 scripts/provider_manager.py compatibility-test --candidate-root <候选目录> --format json
py -3 scripts/provider_manager.py activate --candidate-root <候选目录> --target-root <Skill安装根> --install-skills --format json
```

`check-upstream` 只报告候选变化，不改动激活锁。只有固定候选已准备并通过兼容测试后，`activate` 才能改变激活状态。普通 Wizard 任务不会执行这些命令。回退使用 Provider Manager 保存的上一组合，不从网络重新推测版本，也不删除无法证明属于当前事务的目录。

## 验收与限制

- `visual-check` 需要可用的 Chrome 或 Chromium；缺少浏览器时必须如实报告未验证。
- 当前固定版本的自动化交付以其公共 CLI 实际支持的格式为准，不能把交互查看器功能冒充命令行导出能力。
- Windows、Linux、macOS 的工作流定义只是执行入口；只有对应远端任务实际完成后，才能把该平台记录为通过。
- 迁移期完整快照增加约 104 MB 仓库占用；删除前必须再次证明网络安装、完整离线缓存、旧路径解析和失败回退均通过真实端到端测试。
