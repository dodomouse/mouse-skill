# 外部互联网 Skill 与 Provider 说明

本文件记录互联网第三方 Skill、工具和受管外部能力提供方（Provider，即由 mouse-skill 内部适配器核对并调用的运行组件）的来源与安装边界。适配器是负责构造受控参数、核对运行身份并归一化输出的仓内代码。本仓库默认不保存第三方源码、上游安装器副本或生成包装器；允许保存经过审计的冻结依赖文件。Archify 的固定完整工作树暂时保留在 `3rd-project/archify`，直到网络安装、离线缓存、旧安装兼容和完整回退均通过端到端验证。快照内的上游 `SKILL.md` 只是原样文件，不进入 mouse-skill 的公开清单或路由。

根安装器通过 `scripts/provider_manager.py` 执行五个代码智能 Provider、CLI-Anything 与公开 Skill 的统一事务。现有 `scripts/external_dependency_bootstrap.py` 是纯兼容转发入口：命令行和 Python 调用都委托 Provider Manager，再由仓内静态 legacy adapter（旧依赖适配器）保留 CLI-Anything 的既有语义。兼容入口不再拥有 Provider 定义、事务状态或安装结果；该旧依赖的认领和恢复也由同一次 Provider Manager 事务负责。Provider 品牌不会注册为公开 Skill，用户继续通过稳定的 `wuyong-*` 能力表达目的。

非 skill 的外部上游项目放在 [external-projects/](./external-projects/)。例如 TACO 不是可安装 skill，本仓只在 `external-projects/taco-observational-context-compression.md` 和 `upstream-audits/taco-observational-context-compression.md` 记录 no-vendor 采用关系。

如果 AI 被要求安装外部 skill，应优先使用下面列出的官方页面、GitHub 链接或安装命令。运行 mouse-skill 根 `install.*` 只处理当前安装合同明确列出的外部依赖；已移除外部方法不属于安装、检测或执行范围。

## 独立 Skill 的固定上游

以下两个项目以独立 `wuyong-*` Skill 安装，并在 `3rd-project/` 保存完整固定源码。
它们的上游版本由各自 `*.upstream.json` 记录，不属于五项 Provider Lock 或 CLI-Anything 的软件清单。
检查本工程全部外部更新时，应同时核对这两份快照。

| 官方来源 | 本工程 Skill | 固定上游版本 | 同步与核验入口 |
| --- | --- | --- | --- |
| [QingYunA/answer-me-with-html](https://github.com/QingYunA/answer-me-with-html) | `wuyong-answer-html` 0.1.3 | 0.5.11 | `scripts/update_answer_html_snapshot.py`；默认输出到工作目录 `output`，显式路径优先 |
| [mzopedia/simplified-technical-chinese](https://github.com/mzopedia/simplified-technical-chinese) | `wuyong-simplified-technical-chinese` 0.1.0 | 0.2 | `scripts/update_stc_snapshot.py`；独立只读检查，Wizard 按需接入 |

两个同步入口均从只读本地 Git 固定提交更新，可用 `verify` 核验完整快照与随 Skill 分发的运行文件。

## Less AI Tone 的外部检测材料

[`larashero3-dotcom/lieflat-less-ai-tone`](https://github.com/larashero3-dotcom/lieflat-less-ai-tone)
以固定提交 `53160078a04926d98de57a233549612d1b89bdc9` 为来源，作者署名为 shiujan，许可证为
CC BY-NC 4.0。其非商业限制及署名随必要运行材料保留；商用授权未核验。

`wuyong-less-ai-tone/scripts/vendor/lieflat-less-ai-tone/` 仅携带检测源码、语义判据和许可证，
不复制上游 Skill 为公开入口，不安装研究语料、报告工具或模型服务。
来源与摘要见 [固定依赖清单](wuyong-less-ai-tone/upstream.lock.json)，使用边界见
[本地适配说明](wuyong-less-ai-tone/references/lieflat-integration.md)。
`scripts/update_less_ai_tone_snapshot.py verify` 可离线核验，`sync --source-root <local-checkout>`
从只读本地 Git 的固定提交同步；不追随远端最新分支。

`wuyong-less-ai-tone` 0.3.0 还吸收以下三份固定编辑材料，均为 MIT 许可。运行包保留原创采用说明、
审阅来源和各自许可证，不新增公开 Skill，也不运行上游插件、安装器或订阅模型评测。

| 来源 | 固定版本或修订 | 提交 |
| --- | --- | --- |
| [MrGeDiao/shuorenhua](https://github.com/MrGeDiao/shuorenhua) | 2.6.1 | `9b91ed9464b944258c5031993c5e7d5d4e9637a8` |
| [blader/humanizer](https://github.com/blader/humanizer) | 3.1.0 | `0ef9fe5bc3572734fd3ae6c448fe00a30cd5dcf0` |
| [op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh) | 2026-09-23 | `f4518a8eab97b8bfebc66a89d34320a89bef6930` |

来源清单为 [guides.lock.json](wuyong-less-ai-tone/guides.lock.json)，本地只读核验入口为
`python3 wuyong-less-ai-tone/scripts/guide_sources.py verify`。它核对安装包的记录与许可，
不联网确认远端新鲜度，不将许可核验或表达命中作为写作质量门禁。

## 默认 Diagram Design 资源包

[cathrynlavery/diagram-design](https://github.com/cathrynlavery/diagram-design) 以 MIT 许可提供设计参考、模板与辅助脚本。
当前固定为 2.6.141，提交 `f24d98b05e2d7a5e68c2dedfe46e5b7173f50118`。
根安装与独立 Wizard 安装默认部署到技能根的 `.wuyong-diagram-design/<commit>`，
不注册公开 Skill，不增加第六个 executable Provider。安装只复制已核对资源，不运行上游安装器或脚本。

固定身份与逐文件摘要见 [资源 Lock](wuyong-task-wizard/internal-modules/wuyong-diagram-designer/templates/diagram-design-lock.json)，
使用边界见 [Diagram Designer 接入合同](wuyong-task-wizard/internal-modules/wuyong-diagram-designer/references/diagram-design-integration.md)。
`--offline-cache` 另需 `diagram-design-<commit>.zip`；`--skip-external-dependencies` 显式跳过。
资源独立原子安装，后续 Provider 事务失败时保留已完成资源供重试。旧版本或未知内容不会自动删除。

## mouse-skill 受管 Provider

统一元数据位于：

- [Provider Catalog](./external-projects/provider-catalog.json)：描述身份、能力和默认运行政策，不保存任意可执行命令；
- [Provider Lock](./external-projects/provider-lock.json)：固定版本、提交、归档完整性、冻结依赖和适配器版本；
- [Compatibility Matrix](./external-projects/compatibility-matrix.json)：兼容矩阵，声明当前平台、运行时和能力兼容关系；
- [Provider 说明目录](./external-projects/providers/)：记录各项目的采用、限制、更新和回退方式。

### 固定版本和运行要求

下表中的 active lock 是当前生效的固定版本清单；artifact 是从包注册表或官方仓库取得并核对的发布制品。

| Provider | 官方来源与 active lock | 运行要求 | 受管用途 |
| --- | --- | --- | --- |
| Graphify | [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify)，PyPI 包 `graphifyy` `0.9.102`，标签 `v0.9.102`，提交 `59b5ab1151e031fb42e39cfc9a50bf96f2d57ae0` | Python `>=3.10`；独立 Python 环境；固定 `pdf`、`office`、`chinese` 附加依赖；离线构建固定 `setuptools==82.0.1` 轮文件 | 必需离线路径确定性提取代码、Markdown 和 PDF 候选并保留来源位置；Office 依赖随环境安装，但 Office 处理仅在另行授权后经 `document-extraction` 调用；模型语义增强后端不随标准安装提供，也必须另行授权和配置；不替代 Code Map |
| code-review-graph | [tirth8205/code-review-graph](https://github.com/tirth8205/code-review-graph)，PyPI 包 `code-review-graph` `2.3.9`，标签 `v2.3.9`，提交 `343ab7cea29d47a3e805381e09f8243a43d43d88` | Python `>=3.10`；独立 Python 环境；冻结完整核心依赖而不选择附加依赖。核心虽含 MCP 与文件观察库，也不创建 MCP 配置、Hook 或常驻服务 | 差异影响、受影响流程、最小审查上下文和测试缺口候选；不启动 MCP（模型上下文协议）服务或 daemon（常驻后台进程） |
| CodeGraph | [colbymchenry/codegraph](https://github.com/colbymchenry/codegraph)，npm 包 `@colbymchenry/codegraph` `1.6.2`，标签 `v1.6.2`，提交 `6560052a6f856855d3f71eee838fd66ccfa4285d` | Node.js `>=20 <25`；受管本地安装根；禁止全局安装 | 符号、源位置、调用者、被调用者和精确影响查询 |
| Archify | [tt-a1i/archify](https://github.com/tt-a1i/archify)，`3.2.0`，固定提交 `208acba8d412335185b2056fedf54b3405df43fb` | Node.js `>=18`；标准 Provider 组使用 `>=20 <25`，同时满足 CodeGraph | 通过 Diagram Designer（内部图形设计组件）完成图形 guide、validate、deliver、visual-check 和 compare |

xerj 固定为 `1.0.0-rc.100`，采用 Apache-2.0 许可证。官方来源为 [xerj-org/xerj](https://github.com/xerj-org/xerj)，六种平台与架构的发行包均锁定 SHA-256。安装器只读取与宿主匹配的包，不运行上游安装脚本，不安装上游 Skill。版本名仍含 RC；各平台的实际验证状态见 [xerj 接入说明](external-projects/providers/xerj.md)。

其余 Provider 延续此前核对的固定来源，不自动追随上游 `main`。Python Provider 使用从固定发布清单生成并带摘要核对的仓内 `uv.lock`，CodeGraph 使用仓内固定 `package-lock.json`，Archify 延续完整工作树身份核对。

### 统一隔离安装顺序

Diagram Design 独立资源安装完成后，标准 `install.ps1` 或 `install.sh` 对每个 Skill 安装根按以下顺序执行原 Provider/Skill 事务：

1. 检查安装根、Python、Node.js、实际使用的包工具、网络或离线缓存模式和并发事务。
2. 在事务临时目录下载或读取全部固定 Provider artifact，并准备隔离环境；此时不修改正式 Provider 或公开 Skills。
3. 核对官方来源、版本、完整性、冻结依赖、包身份、运行时身份和兼容矩阵。
4. 把候选 Provider 准备到 mouse-skill 管理的 `.wuyong-third-party/` 隔离目录结构中。
5. 使用受管入口绝对路径逐个执行版本、doctor（健康诊断）和 adapter handshake（适配器握手，即确认请求、运行身份与输出合同一致），并在提交前运行固定小型能力夹具：Graphify 离线代码提取、code-review-graph 只读建图、CodeGraph 索引与查询、Archify 校验与交付。XERJ 在安装时核对版本、帮助和 `autoindex` 命令合同，真实索引与查询由独立端到端验收检查。每步都限制时间和输出，禁止残留后台进程，结果写入 Provider 安装回执。
6. 五个必需 Provider 全部成功后，才按公开 Skill Registry（技能注册表）暂存、核对并更新当前 11 个公开 Skills。
7. 从最终安装后的 Wizard 执行 Provider 与 Skills 交叉核对，确认适配器、Diagram Designer、能力元数据和运行清单一致。
8. 写入 `provider-runtime.json` 与完整安装回执，并在所有检查成功后清理事务临时目录。

任何必需 Provider 的下载、缓存读取、核对、安装或握手失败时，公开 Skills 保持不变。Provider 已认领而后续 Skill 安装或交叉核对失败时，安装器必须尽力恢复本次安装前的 Provider、运行清单和 Skills，不能留下新旧版本混合组合。

Provider 只安装到当前 Skill 根的 `.wuyong-third-party/`。安装阶段的 `uv`、pip 和 npm 可写缓存、用户配置替代目录、临时目录都固定到本次事务目录；离线 npm 缓存先复制到事务私有目录，再由 npm 读取和更新。不得修改系统 Python、全局 Node.js、npm 全局目录、用户缓存、命令搜索路径（`PATH`）、命令行启动配置、用户级 Codex/Claude/Cursor 配置或其他工具目录。旧 `.wuyong-third-party/archify` 至少保留一个兼容周期的受控解析，但不能被 `PATH` 中的另一个 Archify 替代。

Graphify `0.9.102` 的标准离线检查不调用模型服务：代码通过公共 CLI 的 `--code-only` 运行；Markdown 和 PDF 通过仓内桥接器调用固定发行包的本地提取器。Markdown 候选保留工作区相对路径和行定位，PDF 候选保留工作区相对路径和页码。模型语义增强必须由上层任务按能力和网络政策单独选择，不是必需 Provider 的安装、握手或离线提取成功条件。

Graphify、code-review-graph 和 CodeGraph 的正式目录使用 `Provider ID + 激活锁条目摘要` 派生的短物理名，完整版本、artifact 和来源身份仍只由运行清单与回执解释；Archify 在兼容周期内保持旧受管位置。Windows 前置检查会同时估算最终目录和事务暂存目录的最长路径；深路径实装回执记录的安装期预算最长为 286 字符，提交后的受管树实测最长为 266 字符。互操作上限收紧为 288 字符，超出时会在创建受管目录前阻断并提示使用更短的 Skill 安装根。该数值是 Python、uv、npm 与四个 CLI 共同通过实装验证的预算，不是对 Windows 内核最大路径的声明。

### 运行与候选边界

- Graphify、CodeGraph 和 code-review-graph 的原始输出先转换为 Provider Candidate Bundle（候选包，即绑定本次运行回执的待复核节点、关系、影响和测试缺口），不能直接写入 Code Map 或 Business Map。
- Graphify 的 `EXTRACTED` 仍是候选，`INFERRED` 最高为 `possible` 或 `review_required`，`AMBIGUOUS` 保留为未解析身份；community（图聚类产生的群组）不能自动成为模块或领域。
- code-review-graph 的受影响流程、风险分数、最小上下文和测试缺口只用于审查候选；CodeGraph 的符号与调用关系只构成实现侧观察。
- Business Map 仍是业务事实及正式代码业务关联的唯一采用负责人；Code Map 仍是当前实现事实和确定性影响查询负责人。
- Provider 的置信度、风险分数、影响范围、测试缺口或图形成功都不能把审查发现或整个任务升级为已验证。最终状态仍由真实测试、构建、运行结果和实际改动范围核对决定。
- 过期或未绑定当前代码修订的索引不能支撑高置信度结论；输出截断必须保留已展示数量、总量或等价信息。

新增 xerj 后，旧四工具组合可以升级为五工具组合。安装事务失败时仍恢复升级前的组合。
显式历史回滚暂不跨越这次 Provider 集合变化；请求此类回滚时会拒绝执行，并保留当前安装和旧快照。
同为五工具组合的历史回滚沿用现有合同。

普通 Wizard 任务不会因为 Provider 缺失而联网安装，也不会自动检查或激活上游新版本。Provider 不可用时可以保留内建 Code Map 和模型原生代码阅读能力，但必须明确报告对应能力不可用，不能把降级结果描述成完整 Provider 分析。Archify 新图失败时不允许静默换用旧绘制器并声称成功。

### 安装模式、离线缓存和更新

- `install`：根据 active lock 联网取得固定 artifact，完成统一事务安装。
- `check`：只核对当前安装，不下载、不修改。
- `dry-run`：只展示将处理的 Provider、版本、目标和动作，不下载、不修改。
- `doctor`：从受管运行清单核对身份并执行有界健康检查，不搜索全局同名命令。
- 离线安装：根安装器的 `--offline-cache <CacheRoot>` 只读取与 active lock 绑定的五个代码智能 Provider 受控缓存；缓存缺项、摘要不符或身份不符时失败，不回退联网。该缓存不收录兼容依赖 CLI-Anything；全新的隔离用户目录必须先执行 `scripts/external_dependency_bootstrap.py --mode ensure --provider cli-anything --scope user --codex-home <CodexHome> --home <Home>` 联网安装并核对这一必需前置，或者先完成一次标准联网根安装。离线阶段不会为缺失的兼容依赖回退联网。

受控缓存使用 SHA-256 内容地址布局 `objects/sha256/<前两位>/<完整摘要>`，逻辑文件名、所属 Provider 和用途保存在 `provider-cache-manifest.json`。相同字节只存一份，安装前先把已核对对象物化到本次事务的只读视图。四个缓存子命令不安装 Provider：

```powershell
py -3 scripts\provider_manager.py cache-prepare --cache-root <CacheRoot> --import-cache <FlatCache>
py -3 scripts\provider_manager.py cache-status --cache-root <CacheRoot>
py -3 scripts\provider_manager.py cache-verify --cache-root <CacheRoot>
py -3 scripts\provider_manager.py cache-prune --cache-root <CacheRoot> --active-install-root <SkillInstallRoot>
```

- `cache-prepare` 从现有平面缓存导入固定 Provider artifact、冻结 Python 依赖和 CodeGraph npm 缓存，核对摘要后按内容去重；受控缓存根与导入根必须不同。Graphify 和 code-review-graph 的 `requirements.locked.txt` 是由 active lock 已绑定的 `uv.lock`、`pyproject.toml` 与固定 extras 生成的仓内投影，正式元数据检查会在离线环境重跑 `uv export --frozen --no-header` 并逐字对账；平面缓存中的 requirements 缺失或规范化后不一致都会失败。
- `cache-status` 只读报告对象数、逻辑字节、实际内容字节和去重节省量；无效缓存报告不可用。
- 旧四工具受控缓存先按原代清单、对象身份和代际记录核对，再生成包含 XERJ 的新缓存。缺少原代证明时拒绝换代并保留缓存，不用当前五工具 Lock 重新解释旧清单。
- `cache-verify` 逐对象核对清单、摘要和当前 active lock，任一对象缺失或改变即失败。
- `cache-prune` 不安装 Provider。它持有缓存操作租约（跨进程互斥凭据），核对当前清单、活动安装引用和退休对象，只删除在连续受控换代中已证明归属、已经退休且没有活动引用的精确 CAS（内容地址存储）对象及其归属旁路记录。活动对象、未知对象、身份不符或被替换的对象一律保留并报告失败；双槽状态记录支持进程意外退出后的精确续作。

Provider Manager 新增的受保护 Python 投影由可审查的 `.py.source` 文件生成；维护时用以下命令核对两者没有漂移：

```powershell
py -3 scripts\sync_provider_runtime_sources.py.source --check --format json
```

上游版本检查和正式采用是分离动作：

```text
check-upstream → prepare-candidate → compatibility-test → activate
```

- `check-upstream` 只报告候选变化，不修改 active lock、受管运行目录或 Skills。
- `prepare-candidate` 必须通过 `--candidate-lock` 指定完整候选 Lock；候选版本需要不同兼容声明时，再通过 `--candidate-compatibility` 指定候选兼容矩阵。Manager 把两份合同和摘要复制到空的 `--candidate-root`，并按候选而不是当前 active lock 准备隔离安装。
- `compatibility-test` 只读取该候选目录中已绑定摘要的 Lock、兼容矩阵和候选运行组合；文件在准备后发生变化会直接阻断。
- `activate` 必须显式提供 `--target-root --install-skills`，而且目标中必须已有一组身份完整的 Provider 与公开 Skill Registry 对应的完整 Skills（当前 10 个）。它先在仓库同卷事务目录采用候选 `provider-lock.json` 和兼容矩阵，再安装并核对候选 Provider/Skills；任一步失败会同时恢复仓库合同和目标组合。成功后只保留一代可回退快照。
- 安装事务在 Provider 提交后发生 Skill 或交叉核对失败时，会自动恢复旧 Provider bundle、运行清单和
  Skills。独立的历史版本 `rollback` 子命令会恢复上一代 Provider、Skills、运行清单、安装回执以及当时的 active Lock/兼容矩阵；没有安全快照或身份不符时明确阻断，不猜测恢复目标。

```powershell
py -3 scripts\provider_manager.py prepare-candidate --candidate-root <CandidateRoot> --candidate-lock <CandidateLock.json> [--candidate-compatibility <Compatibility.json>]
py -3 scripts\provider_manager.py compatibility-test --candidate-root <CandidateRoot>
py -3 scripts\provider_manager.py activate --candidate-root <CandidateRoot> --target-root <SkillInstallRoot> --install-skills --install-mode copy
py -3 scripts\provider_manager.py rollback --target-root <SkillInstallRoot>
```

`.github/workflows/provider-platform-e2e.yml` 为 `main` 推送和手动触发提供 Windows、Ubuntu、macOS 三个平台的真实根安装、五 Provider 端到端检查、交叉核对与幂等重装入口。工作流定义本身不等于远端结果；只有对应 GitHub 托管运行完成后，才能报告某个平台通过。

### 严禁调用的上游路径

根安装器和普通 Wizard 任务不得执行：

```text
graphify install
code-review-graph install
codegraph install
codegraph upgrade
codegraph daemon start
npx skills add tt-a1i/archify ...
npx skills use tt-a1i/archify ...
```

同样禁止全局 pip、pipx、`uv tool`、`npm install -g`，禁止安装上游独立 Skill、MCP 配置、Git 钩子（仓库事件触发脚本）、持续监视、daemon、外部监听或其他常驻后台进程，禁止 `curl | bash`、`irm ... | iex`，也禁止修改用户的 Agent 配置、环境变量持久配置、`PATH` 或命令行启动配置。Provider Hub（内部 Provider 解析和执行库）只调用完成当前能力所需的普通库入口或短生命周期 CLI（命令行接口）。XERJ 可在限定预算内启动仅监听 `127.0.0.1` 的私有节点，查询结束后必须清理自己创建的进程与索引；清理未能验证时报告阻断。

## Claude Code Top 10 Skills

来源文章：

- 标题：`Claude Code 十个最值得装的 Skills：不是越多越能打，是这 10 个最能打！！`
- 原文：<https://mp.weixin.qq.com/s/9OOV_phsQacXQjeUF1jVug>
- 读取日期：2026-04-20

### 主清单

| Skill | 页面 | 安装命令 | 作用 |
| --- | --- | --- | --- |
| `agent-browser` | <https://skills.sh/vercel-labs/agent-browser/agent-browser> | `npx skills add vercel-labs/agent-browser@agent-browser -g -y` | 浏览器操作、网页执行、页面自动化 |
| `find-skills` | <https://skills.sh/vercel-labs/skills/find-skills> | `npx skills add vercel-labs/skills@find-skills -g -y` | 搜索现有 skill |
| `summarize` | <https://github.com/openclaw/openclaw/tree/v2026.10.10/skills/summarize> | `npx skills add openclaw/openclaw --skill summarize -g -y` | 长网页、长文档、转录内容总结 |
| `skill-creator` | <https://skills.sh/anthropics/skills/skill-creator> | `npx skills add anthropics/skills@skill-creator -g -y` | 把个人或团队流程沉淀成 skill |
| `tmux` | <https://github.com/openclaw/openclaw/tree/v2026.10.10/skills/tmux> | `npx skills add openclaw/openclaw --skill tmux -g -y` | 长会话、终端控制、持久任务协同 |
| `webapp-testing` | <https://skills.sh/anthropics/skills/webapp-testing> | `npx skills add anthropics/skills@webapp-testing -g -y` | Web 测试、E2E、Playwright 流程 |
| `gws-docs` | <https://skills.sh/googleworkspace/cli/gws-docs> | `npx skills add googleworkspace/cli@gws-docs -g -y` | 技术文档、README、API 文档维护 |
| `code-refactoring` | <https://skills.sh/supercent-io/skills-template/code-refactoring> | 暂停：公开仓库返回 `404`，来源未核实 | 重构、代码审视、工程实践 |
| `changelog-maintenance` | <https://skills.sh/supercent-io/skills-template/changelog-maintenance> | 暂停：公开仓库返回 `404`，来源未核实 | 变更记录、提交流程、发布协作 |
| `research` | <https://skills.sh/tavily-ai/skills/research> | `npx skills add tavily-ai/skills@research -g -y` | 查资料、读网页、提取信息、比较方案 |

备选条目：

- testing strategies：<https://skills.sh/supercent-io/skills-template/testing-strategies>（2026-11-05：公开仓库返回 `404`，来源未核实）
- refactor：<https://skills.sh/github/awesome-copilot/refactor>
- changelog automation：<https://skills.sh/wshobson/agents/changelog-automation>
- deep research：<https://skills.sh/199-biotechnologies/claude-deep-research-skill/deep-research>

2026-11-05 已核对上述公开仓库。`steipete/clawdis` 已重定向到 `openclaw/openclaw`，
固定标签内仍有 `summarize` 与 `tmux`。这些来源只供人工选择，不进入本工程安装事务。
表中安装示例未执行，安装兼容性为 `unverified`。完整来源状态见
[本次上游核对](upstream-audits/external-applications-2026-11-05.md)。

推荐顺序：

- 第一梯队：`agent-browser`、`summarize`、`find-skills`
- 第二梯队：`skill-creator`、`tmux`、`webapp-testing`、`gws-docs`、`code-refactoring`、`changelog-maintenance`、`research`

## Agent 能力栈

这些是可选外部工具或 skill 来源。当前仓库只记录来源，不保存源码。

### Self-improvement / correction proposal references

这些条目只作为显式 correction proposal 的历史设计来源。本仓不 vendor 这些第三方源码，
不复制其 hooks、脚本、模板或目录结构。普通任务不加载历史错误、不自动反思；只有用户明确
指出错误、错误重复发生、存在稳定项目 gotcha，或用户要求沉淀时，才由 Artifact Provenance
提出 proposal。

| Skill / Tool | 来源链接 | 安装入口 | 本仓吸收点 | 本仓拒绝点 |
| --- | --- | --- | --- | --- |
| `self-improvement` by pskoett self-improving-agent | <https://clawhub.ai/pskoett/self-improving-agent>；<https://github.com/pskoett/self-improving-agent>；OpenClaw mirror: <https://github.com/openclaw/skills/tree/main/skills/pskoett/self-improving-agent>；marketplace: <https://claudemarketplaces.com/skills/pskoett/self-improving-agent/self-improvement> | `npx skills add https://github.com/pskoett/self-improving-agent --skill self-improvement` | correction / error / feature request ledger、structured entry、duplicate linking、promotion、preflight review | 不复制源码；不强制 `.learnings/`；不安装 hooks；不自动写全局 memory |
| `self-improving` by ivangdavila | <https://clawhub.ai/ivangdavila/self-improving> | `openclaw skills install self-improving` | HOT / WARM / COLD 分层、`memory.md`、`corrections.md`、`projects/`、`domains/`、`archive/`、self-reflection、晋升/降级思想 | 不使用 `~/self-improving/` 作为默认落点；不自动读取用户主目录无关文件；不复制 hooks 或模板 |
| `extract-learnings` by hmps | <https://smithery.ai/skills/hmps/extract-learnings> | `npx -y smithery skill add hmps/extract-learnings` | 只从真实 mistakes、corrections、rework 提取 future directive；忽略正常迭代 | 不复制示例或模板；不把工作总结当 correction memory |
| `failure-memory-log` / error logging reference | <https://playbooks.com/skills/openclaw/skills/failure-memory-log> | `npx playbooks add skill openclaw/skills --skill failure-memory-log` | 失败模式、pitfall recall、避免记录一次性或故意失败 | `error-logging` 精确源未固定；不 vendor；不把工具输出原文写进 Markdown memory |
| `memory-protocol` | <https://explainx.ai/skills/jwilger/agent-skills/memory-protocol> | `npx skills add https://github.com/jwilger/agent-skills --skill memory-protocol` | memory scope、MCP-backed recall 思想 | 本仓不依赖 Memento MCP；不可访问时记录 external reference unavailable |
| Reflect MCP | <https://mcpmarket.com/server/reflect> | 按 marketplace 页面安装 MCP server | deduplication、confidence scoring、lesson storage 思想 | 本仓不新增 MCP 依赖；只保留思想参考 |

### CLI-Anything

- 官方仓库：<https://github.com/HKUDS/CLI-Anything>
- 官方 Hub：<https://clianything.cc/>
- 类型：Codex skill / CLI-Hub / GUI harness 方法集合
- 作用：把 GUI 应用、服务或源码仓库包装成 agent 可调用的 CLI harness；也可通过 CLI-Hub 浏览、安装和管理社区已构建的 CLI。
- 当前审计版本：`v0.4.0`，commit `dc7392489222dbcc520817609290755d6dd8b0bb`
- Codex canonical 安装入口：clone 官方仓库到仓库外临时目录，然后调用上游 bundled installer：

```powershell
git clone --depth 1 --branch v0.4.0 https://github.com/HKUDS/CLI-Anything.git <external-temp>CLI-Anything
& <external-temp>\CLI-Anything\codex-skill\scripts\install.ps1
```

```bash
git clone --depth 1 --branch v0.4.0 https://github.com/HKUDS/CLI-Anything.git <external-temp>/CLI-Anything
bash <external-temp>/CLI-Anything/codex-skill/scripts/install.sh
```

- CLI-Hub 是另一用途，可按官方说明安装：

```bash
pip install cli-anything-hub
cli-hub install <name>
```

- 旧 `npx skills add HKUDS/CLI-Anything ...` 不再作为本仓 Codex 安装 source of truth。
- 本仓使用边界：不 vendor 上游源码、installer、`agent-harness/` 或示例 CLI；安装只在仓库外临时 clone，上游 installer 先写事务私有 `CODEX_HOME`，staged skill 通过 identity 复验后再以 nonce/目录 identity 原子认领正式 root。无法证明所有权的并发 footprint 一律保留。目标安装中须同时存在 canonical `SKILL.md` 与 `references/HARNESS.md` 才算 identity verified。新目标 CLI 默认 quarantined。production `run_audit()` 在没有宿主提供的内核沙箱 backend 与固定 verifier trust anchor 时会在创建审计 artifact 或执行目标前拒绝；仓内 `_run_bounded` 注入只用于单测审计逻辑，不是生产沙箱。未来 backend 仍须绑定 CLI-Anything self-check、目标原生 E2E、读取受控 observations 的 host-pinned verifier、只读负向探针与 ARTIFACT_ROOT 证据，并由 Policy 精确授权 capability receipt SHA256。provider 不 ready 或 host backend 缺失时保持 `host_capability_required`，不在调试时临时安装/生成/升级。

### addyosmani/agent-skills

- 官方仓库：<https://github.com/addyosmani/agent-skills>
- 类型：外部 agent skill pack / engineering workflow skills
- License：MIT
- 核对日期：2026-11-05；正式发布为 [0.6.15](https://github.com/addyosmani/agent-skills/releases/tag/0.6.15)。
- 作用：提供覆盖 spec、plan、build、test、review、simplify、ship 的工程化 Skill。该标签的 `skills/` 含 25 项，其中包括 `using-agent-skills`。
- Claude Code 安装入口：

```text
/plugin marketplace add https://github.com/addyosmani/agent-skills.git
/plugin install agent-skills@addy-agent-skills
```

- Gemini CLI 安装入口：

```bash
gemini skills install https://github.com/addyosmani/agent-skills.git --path skills
```

- 本仓使用边界：只记录来源链接、用途和官方安装入口；不 vendor `addyosmani/agent-skills` 源码，不复制其 `skills/`、`agents/`、`hooks/`、`scripts/`、plugin metadata 或 setup docs。若吸收其中流程思想，必须写成本仓原创 `wuyong-*` 规则，并在 [upstream-audits/addyosmani-agent-skills.md](./upstream-audits/addyosmani-agent-skills.md) 记录 no-vendor adoption decision。

### Multica self-hosting

- 官方仓库：<https://github.com/multica-ai/multica>
- 自托管指南：<https://github.com/multica-ai/multica/blob/main/SELF_HOSTING.md>
- 类型：外部 agent runtime / self-hosted coordination platform / CLI daemon
- 2026-11-05 核对正式发布为 [v0.8.0](https://github.com/multica-ai/multica/releases/tag/v0.8.0)。许可证分类保持 `unknown`：GitHub 返回 `NOASSERTION`，原文为 [Multica License](https://github.com/multica-ai/multica/blob/v0.8.0/LICENSE)，含 Apache 正文与附加条件。
- 作用：自托管 Multica 后，通过 Web app、后端 API、PostgreSQL/pgvector、`multica` CLI 和本地 daemon 连接本机 AI agent CLI，让本地机器作为 runtime 执行分配任务。
- 前置条件：Docker、Docker Compose；CLI-only 场景可按官方说明用 Homebrew 安装 `multica` CLI；本机还需要至少一个 AI agent CLI，例如 `codex`、`claude`、`copilot`、`opencode` 等。
- 官方快速安装入口：

```bash
curl -fsSL https://raw.githubusercontent.com/multica-ai/multica/main/scripts/install.sh | bash -s -- --with-server
multica setup self-host
```

- CLI-only 安装入口：

```bash
brew install multica-ai/tap/multica
multica setup self-host
```

- 常用验证命令：

```bash
multica daemon status
```

- 本仓使用边界：只记录官方链接、用途和安装入口；不 vendor `multica-ai/multica` 源码，不复制其 Docker Compose、脚本、模板或配置。涉及 `curl | bash`、Docker 服务启动、daemon 常驻、浏览器登录、外部 agent CLI 发现或公开域名/TLS 配置时，必须先说明前置条件、影响范围和 credential / token 风险，再取得用户确认。

### Non-skill external projects

TACO 属于非 skill 外部项目：<https://github.com/multimodal-art-projection/TACO>。它只作为 observational context compression 的设计参考，不写成可安装 skill，不复制源码，不放入本文件的安装清单；维护入口见 [external-projects/](./external-projects/)。

### 已移除外部方法

- GitHub official source（官方仓库，只读）：<https://github.com/obra/superpowers>
- 本仓只把该 GitHub 仓库作为历史实现的只读审计来源，用于必要的来源追溯；它不是本仓能力、依赖或执行入口。
- 本仓不安装、检测、调用、信任、适配或回退到该外部方法，也不记录其安装身份、安装命令、安装参数、固定版本或任何宿主集成信息。
- 用户提及旧名称时，由当前 `wuyong-task-wizard` 合同处理输入；不得从本节推导安装、检测、调用或兼容行为。

## AI 处理规则

1. 外部 skill 只从本文件读取说明和链接。
2. 不要在本仓库新增第三方源码目录。
3. 不要假设本仓库有 `scripts/install-claude-code-top10.*` 或 `scripts/install-agent-stack.*`。
4. 如果用户要求安装，优先执行对应官方安装命令。
5. 如果安装命令涉及联网、`npx`、`git clone` 或全局安装，先说明前置条件和影响范围。
