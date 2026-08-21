# 外部互联网 Skill 说明

本文件只记录互联网第三方 Skill 或工具的说明、来源链接和安装入口。本仓库默认不保存这些第三方源码、上游 installer 副本或生成 wrapper。根安装器可调用 `scripts/external_dependency_bootstrap.py` 处理已登记外部依赖；另一个明确例外是 Archify 非 Skill 运行组件，其固定完整工作树位于 `3rd-project/archify`，并随 Wizard 安装到隐藏目录。快照内的上游 `SKILL.md` 只是原样文件，不进入 mouse-skill 的公开清单或路由。

非 skill 的外部上游项目放在 [external-projects/](./external-projects/)。例如 TACO 不是可安装 skill，本仓只在 `external-projects/taco-observational-context-compression.md` 和 `upstream-audits/taco-observational-context-compression.md` 记录 no-vendor 采用关系。

如果 AI 被要求安装外部 skill，应优先使用下面列出的官方页面、GitHub 链接或安装命令。运行 mouse-skill 根 `install.*` 只处理当前安装合同明确列出的外部依赖；已移除外部方法不属于安装、检测或执行范围。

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
| `summarize` | <https://skills.sh/steipete/clawdis/summarize> | `npx skills add steipete/clawdis@summarize -g -y` | 长网页、长文档、转录内容总结 |
| `skill-creator` | <https://skills.sh/anthropics/skills/skill-creator> | `npx skills add anthropics/skills@skill-creator -g -y` | 把个人或团队流程沉淀成 skill |
| `tmux` | <https://skills.sh/steipete/clawdis/tmux> | `npx skills add steipete/clawdis@tmux -g -y` | 长会话、终端控制、持久任务协同 |
| `webapp-testing` | <https://skills.sh/anthropics/skills/webapp-testing> | `npx skills add anthropics/skills@webapp-testing -g -y` | Web 测试、E2E、Playwright 流程 |
| `gws-docs` | <https://skills.sh/googleworkspace/cli/gws-docs> | `npx skills add googleworkspace/cli@gws-docs -g -y` | 技术文档、README、API 文档维护 |
| `code-refactoring` | <https://skills.sh/supercent-io/skills-template/code-refactoring> | `npx skills add supercent-io/skills-template@code-refactoring -g -y` | 重构、代码审视、工程实践 |
| `changelog-maintenance` | <https://skills.sh/supercent-io/skills-template/changelog-maintenance> | `npx skills add supercent-io/skills-template@changelog-maintenance -g -y` | 变更记录、提交流程、发布协作 |
| `research` | <https://skills.sh/tavily-ai/skills/research> | `npx skills add tavily-ai/skills@research -g -y` | 查资料、读网页、提取信息、比较方案 |

备选条目：

- testing strategies：<https://skills.sh/supercent-io/skills-template/testing-strategies>
- refactor：<https://skills.sh/github/awesome-copilot/refactor>
- changelog automation：<https://skills.sh/wshobson/agents/changelog-automation>
- deep research：<https://skills.sh/199-biotechnologies/claude-deep-research-skill/deep-research>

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
| `self-improvement` by pskoett / peterskoett self-improving-agent | <https://clawhub.ai/pskoett/self-improving-agent>；<https://github.com/peterskoett/self-improving-agent>；OpenClaw mirror: <https://github.com/openclaw/skills/tree/main/skills/pskoett/self-improving-agent>；marketplace: <https://claudemarketplaces.com/skills/pskoett/self-improving-agent/self-improvement> | `npx skills add https://github.com/pskoett/self-improving-agent --skill self-improvement` | correction / error / feature request ledger、structured entry、duplicate linking、promotion、preflight review | 不复制源码；不强制 `.learnings/`；不安装 hooks；不自动写全局 memory |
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
- 读取日期：2026-05-26
- 作用：提供覆盖 spec、plan、build、test、review、simplify、ship 等开发生命周期的工程化 skill；官方 README 当前说明包含 23 个 skills，其中包含 `using-agent-skills` meta-skill。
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

### Ralph Loop

- 官方 PyPI：<https://pypi.org/project/ralph-loop/>
- 官方仓库：<https://github.com/iwebercodes/ralph>
- canonical identity：Python distribution `ralph-loop`，console entry point `ralph`
- 当前审计版本：`0.6.0`；wheel SHA256 `b9e40c4b70e47e7ede8832f33f8c5962db5293a898ef7ca4d91b588ef4ea2a49`
- `ralph-loop` 是 optional compatibility dependency。根安装器默认只做 bounded metadata
  detect：缺失或查询不可用时报告 `optional-unavailable`，不下载 wheel、不创建 venv、
  不执行 `ralph`，也不阻断 repo-managed skill 安装。只有显式运行
  `python3 scripts/external_dependency_bootstrap.py --mode ensure --provider ralph-loop`
  才逐个下载 manifest 中锁定的 10 个 `py3-none-any` wheel、校验 SHA256，并在
  `$CODEX_HOME/external-providers/ralph-loop/0.6.0` 创建专用 venv，以
  `--no-index --no-deps` 从已验证的本地 wheel 闭包安装并执行 import +
  `ralph --version` 烟测。不会调用未锁定传递依赖，也不使用 `pip --user` fallback。

在显式 `--provider ralph-loop` ensure 中，已存在且通过真实 `--version` 烟测的
canonical pipx / Python 安装只报告 equal/outdated/newer，不自动升级或覆盖；缺失时
才创建上述隔离环境。默认 metadata detect 不创建环境。仅 PATH 上存在同名 `ralph`
命令不能证明 identity。

当前上游主要监督 Claude Code，因此 mouse-skill 只把 Ralph Loop 作为安装身份和 compatibility evidence；自动循环执行权属于 Wuyong workflow runtime，不能把 `ralph run` 自动接管 Codex。`JH427/ralph-codex` 是另一个项目，可作为外部参考，但不是本集成的 canonical provider，也不能用于满足 `ralph-loop` identity。

## AI 处理规则

1. 外部 skill 只从本文件读取说明和链接。
2. 不要在本仓库新增第三方源码目录。
3. 不要假设本仓库有 `scripts/install-claude-code-top10.*` 或 `scripts/install-agent-stack.*`。
4. 如果用户要求安装，优先执行对应官方安装命令。
5. 如果安装命令涉及联网、`npx`、`git clone` 或全局安装，先说明前置条件和影响范围。
