# Mouse Skill

吴勇自管理的多宿主 Skill 源码仓库，统一支持 `Codex`、`Claude Opus（Claude Code）` 与 `Gemini（Gemini CLI / Antigravity）`，面向 `GPT-5.6 Sol`、`Claude Opus`、`Gemini` 及更强自主工程模型。这里不再用大量 Skill 教模型如何分析、计划、拆分、Review 或总结；只保留模型无法可靠自证的确定性、安全、持久化、宿主适配和项目知识能力。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for:
  - gpt-5.6-sol
  - claude-opus
  - gemini
  - stronger-successor-models
weak_model_compatibility: best-effort
```

## 使用入口

普通任务按当前宿主使用对应前缀调用唯一公开入口：

```text
$wuyong-task-wizard <task>   # Codex
/wuyong-task-wizard <task>   # Claude Code / Gemini CLI
@wuyong-task-wizard <task>   # Gemini / Antigravity（或渐进式 Skill 激活）
```

工程项目恢复的唯一别名：

```text
$wuyong-task-resume [<task_id>]   # 或 /wuyong-task-resume、@wuyong-task-resume
```

代码审查也可以直接调用，支持增量审查（DELTA）、全量审查（FULL）和定向审查（TARGETED）：

```text
$wuyong-code-review <instruction> # 或 /wuyong-code-review、@wuyong-code-review
```

直接调用仍会归一化到同一个 Wizard 生命周期，共用任务范围、验证和最终报告，不创建第二套会话。用户不需要选择内部路由、运行配置、兼容入口、模块或代理组合；退役调用名只由 Wizard 的中央兼容表轻量归一化，不安装或加载旧组件。

## 当前能力面

<!-- BEGIN GENERATED: public-capabilities -->
<!-- SOURCE OF TRUTH: wuyong-skill-versions.md + skill.capability.json + internal module registry. DO NOT EDIT. -->

公开可安装 Skill 共 13 个；invocation 三轴由 capability metadata 决定：

| Skill | Invocation | 角色 |
| --- | --- | --- |
| `wuyong-task-wizard` | `USER_ENTRY+MODEL_DISCOVERABLE` | 唯一公开任务入口 |
| `wuyong-task-resume` | `USER_ENTRY` | 唯一公开的工程项目恢复别名 |
| `wuyong-code-map` | `USER_ENTRY+MODEL_DISCOVERABLE` | 系统代码地图能力：建立跨层影响、业务行为、架构依赖和测试候选，并提供有界查询、Honest Zero、增量影响与外部候选摄取 |
| `wuyong-architecture` | `USER_ENTRY+MODEL_DISCOVERABLE` | 统一治理领域、上下文、模块、依赖、架构评审、文档、ADR 和渐进重构的 Architecture Intelligence cluster |
| `wuyong-business-map` | `USER_ENTRY+MODEL_DISCOVERABLE` | 业务地图和业务知识图谱能力：管理业务定义、外部资料采用、前端控件业务语义、手册与测试关系、点击路径、领域模型、知识图谱和验证缺口 |
| `wuyong-business-knowledge` | `USER_ENTRY+MODEL_DISCOVERABLE` | 以现有业务地图为前置，研究外部领域知识，并生成可离线浏览的知识站点与复核材料 |
| `wuyong-code-review` | `USER_ENTRY+MODEL_DISCOVERABLE` | 在唯一 Wizard 生命周期内维护 DELTA、FULL、TARGETED 代码审查运行、覆盖率与 Finding 状态合同 |
| `wuyong-simplified-technical-chinese` | `USER_ENTRY+MODEL_DISCOVERABLE` | 固定 STC 规范、词表及只读检查器，支持保真技术写作和独立安装升级 |
| `wuyong-less-ai-tone` | `USER_ENTRY+MODEL_DISCOVERABLE` | 完整合入四个固定上游编辑操作，实际宿主改写/标注/审读及原生前后检测/报告 |
| `wuyong-image` | `USER_ENTRY+MODEL_DISCOVERABLE` | 真实宿主图像生成与编辑，校验实际图像文件 |
| `wuyong-vedio` | `USER_ENTRY+MODEL_DISCOVERABLE` | 分析影片、按旁白或原片时间轴合成带字幕的视频，支持 FFmpeg 混音及 HyperFrames、Remotion 渲染 |
| `wuyong-voice` | `USER_ENTRY+MODEL_DISCOVERABLE` | 通过本地 VoiceStudio 逐句合成、测时、标记超窗旁白，使用本地语音识别引擎转写 WAV |
| `wuyong-workflow-runtime` | `USER_ENTRY+MODEL_DISCOVERABLE` | Deterministic project-local Managed workflow persistence, bounded recovery, path conflict, evidence and resume support. The separate newest-three Wizard Session Store does not trigger admission or become workflow state. |

注册内部 Module 共 7 个，全部为 `INTERNAL_ONLY`：

```text
wuyong-diagram-designer
wuyong-policy-enforcer
wuyong-verification-gate
wuyong-task-context
wuyong-task-init
wuyong-artifact-provenance
wuyong-skill-maintenance
```

Architecture、Code Map、Business Map 与 Business Knowledge 保持用户可直接调用；Workflow Runtime 也保留兼容用户入口并允许 Wizard 按需发现。内部 Module 不进入公开 Registry。
<!-- END GENERATED: public-capabilities -->

## 执行成本合同

Context Cost 不用 `startup_required_files` 代替真实成本。运行 `python3 scripts/context_governance.py --format json` 可分别得到每个 Skill 的 catalog-resident、activation、conditional-reference、active-total、比较 token、accepted-baseline delta 与 historical milestone delta；生成 Registry 保存兼容投影。Token estimate 只用于比较，不是真实 tokenizer oracle。

每次 Wizard 激活都会在调用时工作目录下保存一组 bounded context 与中间产物 manifest，并只保留
`codex_context/wizard-sessions`、`codex_artifact/wizard-sessions`（跨宿主稳定的工程本地目录名）中已验证的最新 3 组。
异常历史原样保留并报告警告，不计入轮换、不阻断新任务；当前持久化及已验证清理执行失败仍阻断。
Direct Execution 仍不创建 task id、Managed snapshot 或 workflow state；写任务记录真实 workspace
baseline（Git worktree 使用 Git evidence，普通目录使用递归 filesystem evidence），最终由 actual
Diff、Scope 与 Verification Gate 判定。Managed Workflow admission 和临时宿主委派的
branch 规则只在 Wizard 指针命中后加载。

需要持久决策轨迹的 admitted Managed Workflow 可按需使用未注册的 `internal-runtime/decision-graph`：
它只保存不可变 Decision、规范引用与因果关系，并生成可重建投影；不加入普通启动上下文，通用
Session Store 也不触发 Decision Graph 或 Managed admission。它不接管 Workflow、Business Map、
Artifact、Policy 或 Verification 的权威数据。

## Windows 与 POSIX 恢复

Task Context 的 POSIX/Windows 安全快照、恢复选择与结果对账由实际实现、能力元数据和平台自检共同约束；缺少必要安全能力时直接阻断，不维护第二套状态机。需要细节时查询 `wuyong-task-context` 和 `wuyong-task-resume` 的正式合同。

## 安装

**本机覆盖安装或重装后不保留旧版安装备份。** 直接运行下方安装命令，无需事先复制旧版。
如果安装期间需要临时移出旧版，按[安装备份清理规则](#安装备份清理规则)处理。

仓库根安装器由统一 Provider Manager（外部能力提供方管理器）执行事务安装。它先检查宿主前置条件，再下载和准备全部必需 Provider，核对固定来源、版本、完整性和运行身份，把它们安装到 Skill 根下的隔离目录，逐个执行健康诊断、基础冒烟检查和适配器握手。六个 Provider 全部成功后，才从公开版本注册表安装 13 个 Skill；最后执行 Provider 与 Skill 的交叉核对并写入安装回执。

任何必需 Provider 失败时，公开 Skill 均保持不变。如果 Provider 已提交到正式目录，而后续 Skill 安装或交叉核对失败，安装器会尽力恢复本次安装前的 Provider、运行清单和 Skill 组合，不留下新旧版本混用状态。

当前激活锁（已经审查并固定的运行版本）如下：

| Provider | 激活版本 | 官方来源 | 运行要求 |
| --- | --- | --- | --- |
| Graphify | `0.9.106` | [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify) | Python `>=3.10 <3.15`，独立环境 |
| code-review-graph | `2.3.9` | [tirth8205/code-review-graph](https://github.com/tirth8205/code-review-graph) | Python `>=3.10 <3.15`，独立环境 |
| CodeGraph | `1.6.2` | [colbymchenry/codegraph](https://github.com/colbymchenry/codegraph) | Node.js `>=20 <25`，本地安装前缀 |
| Archify | `3.2.0` | [tt-a1i/archify](https://github.com/tt-a1i/archify) | Node.js `>=18`，固定提交的托管工作树 |
| xerj | `1.0.0-rc.100` | [xerj-org/xerj](https://github.com/xerj-org/xerj) | 按系统和架构安装固定原生二进制，无需 Rust 工具链 |
| Moli | `1.1.23` | [lexmount/moli](https://github.com/lexmount/moli) | 固定原生无头浏览器；网页读取和 CDP 服务，无需 Rust 工具链 |

运行时统一位于 `<SkillInstallRoot>/.wuyong-third-party/`：Graphify、code-review-graph 和 CodeGraph 使用内容身份派生的短物理目录名，完整版本与来源身份保存在运行清单和回执中；Archify 继续兼容已有 `.wuyong-third-party/archify` 位置。Windows 深路径实装的前置预算记录为 286 字符，提交后的受管树实测最长路径为 266 字符；安装器采用 288 字符的互操作上限，并在写入目标前核算最终目录和事务目录，超出时要求改用更短的 Skill 安装根。安装不会写入全局 Python、Node.js 或 npm 环境，也不会修改 `PATH`、Shell 配置、上游 Skill、MCP 配置、Hook 或后台进程。

xerj 随标准安装交付。Wizard 在工程分析、实现、故障定位和审查需要本地检索时按需调用它。运行限定在当前工作区与任务产物目录，使用短生命周期的本地服务。缺失或失败时报告原因并回退原生搜索；普通任务不会联网补装。来源与限制见 [xerj 接入说明](external-projects/providers/xerj.md)。

Moli 随标准安装交付，Wizard 需要浏览器时优先使用其 `fetch` 或 `serve`/CDP。明确指定的浏览器和已有登录态优先；缺失、失败或协议不支持时报告原因，再回退已授权的宿主浏览器。普通任务不联网补装。见 [Moli 接入说明](external-projects/providers/moli.md)。

标准安装需要已可用的 Python 3、Node.js 20–24、Git 和 uv。安装器会安装上述六个固定版本的配套软件、必需的 CLI-Anything 和 13 个公开技能。

Windows 使用批处理入口，它会选择本机 PowerShell，无须另行安装 PowerShell 7：

```powershell
.\install.bat --copy
```

macOS、Linux 使用原有 Shell 入口：

```bash
bash install.sh
```

默认 `--scope user` 安装到当前用户的 `~/.agents/skills`（由 Codex 与 Antigravity / Gemini 共享发现），也可用 `AISKILL_SKILLS_ROOT` 指定安装根。多宿主专属安装范围包括：`--scope codex-home` 使用 `${CODEX_HOME:-~/.codex}/skills`；`--scope claude-home` 使用 `${CLAUDE_CONFIG_DIR:-~/.claude}/skills`；`--scope gemini-home` 使用 `${GEMINI_CLI_HOME:-~/.gemini}/skills`；不带 `--target-root` 时，`--scope repo` 只提供本工程内使用说明，不执行安装。`--copy` 复制技能，`--link` 链接技能源码；`--help` 只显示帮助，不执行安装。根 `install.ps1` 仍可直接调用。

只读检查当前安装，不下载、不修改：

```powershell
.\install.bat --check-external-dependencies
```

```bash
bash install.sh --check-external-dependencies
```

演练将处理的版本、目标和动作，不下载、不修改：

```powershell
.\install.bat --dry-run-external-dependencies
```

```bash
bash install.sh --dry-run-external-dependencies
```

单独运行 Provider 健康诊断：

```powershell
py -3 -B scripts/provider_manager.py doctor --scope user --format text
```

```bash
python3 -B scripts/provider_manager.py doctor --scope user --format text
```

从完整离线缓存安装五个代码智能 Provider；缓存缺项时直接失败，不会回退联网。该缓存不包含兼容依赖 CLI-Anything：全新的隔离用户目录必须先通过兼容入口联网安装并核对必需的 CLI-Anything，或者先执行一次标准联网根安装。离线阶段发现该必需前置缺失时直接失败：

```powershell
.\install.bat --offline-cache D:\provider-cache
```

```bash
bash install.sh --offline-cache /path/to/provider-cache
```

离线缓存由 Provider Manager 以 SHA-256 内容地址保存，同一字节只存一份，并通过清单绑定当前激活锁。四个缓存子命令分别用于导入、查看、完整核对和安全清理：

```powershell
py -3 scripts\provider_manager.py cache-prepare --cache-root <CacheRoot> --import-cache <FlatCache>
py -3 scripts\provider_manager.py cache-status --cache-root <CacheRoot>
py -3 scripts\provider_manager.py cache-verify --cache-root <CacheRoot>
py -3 scripts\provider_manager.py cache-prune --cache-root <CacheRoot> --active-install-root <SkillInstallRoot>
```

`cache-prune` 持有缓存操作租约（跨进程互斥凭据）后核对活动安装引用。它只删除在连续受控换代中已证明归属、已经退休且没有活动引用的精确 CAS（内容地址存储）对象及其归属旁路记录；活动对象、未知对象、身份不符或被替换的对象一律保留并报告失败。双槽状态记录使清理在进程意外退出后能够按已登记进度继续。

两个 Python Provider 的缓存依赖清单不能由缓存自行声明：仓内 `requirements.locked.txt` 由 active lock 已绑定的 `uv.lock`、`pyproject.toml` 和固定 extras 生成，正式检查在离线环境重跑固定的 `uv export --frozen --no-header` 并逐字比较。缺失或自造的 requirements 即使内部摘要自洽也会被拒绝。

Graphify `0.9.106` 的必需离线能力由两条确定性路径组成：代码使用 `--code-only` 提取，Markdown 和 PDF 由仓内受审查桥接器调用其本地提取器，并保留工作区相对路径、行定位或页码。需要模型参与的语义增强属于可选能力，不是标准安装、健康检查或离线运行的成功条件。

普通 Wizard 任务不会因为 Provider 缺失而自动联网安装，也不会自动检查或激活上游新版本。上游变化检查、
候选准备、兼容性测试和激活必须通过 Provider Manager 的显式子命令分别执行。安装事务内的失败会自动恢复
旧组合；没有安全保留的旧安装回执时，独立历史版本回退会明确阻断。

普通确定性自测不会联网。完成隔离安装后，可显式运行真实 Provider 端到端验收：

```powershell
$env:WUYONG_EXTERNAL_PROVIDER_E2E = "1"
py -3 scripts\provider_e2e.py <SkillInstallRoot>
py -3 -B scripts\provider_side_effect_probe.py selftest
```

仓库还提供 `.github/workflows/provider-platform-e2e.yml`，在 `main` 推送或手动触发时安排 Windows、Ubuntu 和 macOS 的根安装、五个 Provider 实际端到端检查、交叉核对与幂等重装。工作流在安装前后用独立只读探针对比 Python/npm 全局包、进程与持久 PATH、Agent 配置、shell profile 和 Git Hook 摘要，不把安装回执自己的声明当作唯一依据。它只是远端执行入口；在 GitHub 托管运行器真正完成前，不代表三平台已经通过。

安装器不会创建分支、PR、commit、push 或发布。Codex TUI 按键配置默认只检查；修复配置必须由用户另行明确要求。

## 卸载与重新安装

**只更新版本时，直接运行[安装命令](#安装)。** 如果要清理旧副本，按下文操作。
安装器使用当前检出的源码和锁定版本。先确认仓库已包含需要的新版本。

| 现有内容 | 卸载范围 | 重新安装方式 |
| --- | --- | --- |
| `wuyong-*` 技能及内置的上游资源 | 根卸载器会检查同前缀的目录和链接。链接只移除入口。 | 根安装器按注册表安装 13 个技能 |
| 受管外部工具和图形资源 | 核对 `.wuyong-third-party`、`.wuyong-diagram-design` 的归属后移除 | 根安装器按锁定版本安装 |
| Codex 的 `cli-anything` | 仅在回执有效且其他安装目录不再依赖时移除 | 根安装器检查并准备此依赖 |
| 独立安装的第三方技能 | 由原安装工具卸载 | [单独重装外部技能](#单独重装外部技能) |
| 默认及可选音视频仓库、运行环境和模型 | 根卸载器全部保留 | [重装音视频环境](#重装音视频环境) |

### 1. 预览卸载范围

进入 `mouse-skill` 仓库根目录。退出正在使用相关技能的任务。先确认自行修改的技能和配置已保存到源码或相应配置文件中。
**不要删除整个 `~/.agents/skills` 目录。** 其他工具也会使用这个目录。

macOS 和 Linux 在终端执行以下命令。

```bash
bash uninstall.sh --scope user --dry-run
bash install.sh --scope user --copy --dry-run-external-dependencies
```

Windows 在 PowerShell 中执行以下命令。

```powershell
.\uninstall.bat --scope user --dry-run
.\install.bat --scope user --copy --dry-run-external-dependencies
```

Codex 和 Gemini / Antigravity 默认共用 `user` 范围。默认路径为 `~/.agents/skills`。
如已设置 `AISKILL_SKILLS_ROOT`，以预览列出的路径为准。

- 只清理一个宿主时，选择 `codex-home`、`claude-home` 或 `gemini-home`。
- 清理重复安装时，先运行 `bash uninstall.sh --scope all --dry-run`。Windows 使用 `.\uninstall.bat --scope all --dry-run`。
  `all` 包括 Claude 专用目录。它不扫描每个项目，也不代表全部第三方技能。
- 指定单个目录时，卸载命令用 `--target-root <技能目录>` 替代 `--scope`。此模式跳过独立的 CLI-Anything 检查。

核对每一条 `planned` 路径。脚本保留 `retained` 项，跳过 `missing` 项。
如果出现 `blocked`，先按[排查步骤](#卸载受阻时)处理。

### 2. 卸载旧版并安装新版

预览通过后，逐行执行。**任何一步失败就停止。** 卸载成功后，已删除的旧版无法靠安装失败回退来恢复。

```bash
bash uninstall.sh --scope user
bash install.sh --scope user --copy
bash install.sh --scope user --check-external-dependencies
```

```powershell
.\uninstall.bat --scope user
.\install.bat --scope user --copy
.\install.bat --scope user --check-external-dependencies
```

如果预览了 `all` 且要清理所有已知用户目录，只把**卸载命令**改为 `--scope all`。
安装器不接受 `all`。只供 Codex 和 Gemini 共用时，安装一次 `user` 即可。
若还需要 Claude 专用副本，再执行 `bash install.sh --scope claude-home --copy`。

### 安装备份清理规则

1. 安装器可能为回滚创建临时副本或上一版快照。安装或回滚仍在进行时，不要删除这些文件。
2. 安装成功且同一范围的 `--check-external-dependencies` 检查通过后，核对路径和归属，删除本工程本次及历次的安装备份。检查 `~/.agents/wuyong-install-backup-*`、`~/.wuyong-install-backups/` 和安装根下的 `.wuyong-third-party/previous-install/`。清理后无法再用这些副本回退。
3. 保留当前技能、运行清单和安装回执。独立第三方技能、音视频环境、模型和用户数据不在清理范围内。

### 卸载受阻时

1. 给原预览命令加上 `--format json`。查看每个 `blocked` 项的 `path` 和 `reason`。
2. 若存在安装锁，先等安装进程结束。不要手动删锁。
3. 若报告未知文件或历史版本，先核对文件归属。
   对照 `provider-runtime.json` 和 `provider-install-receipt.json` 核对当前版本。
   对图形资源，按安装预览的 `diagram_design_resources.resource_root` 核对当前提交。
   只移出已确认废弃的旧记录或旧资源。保留归属不明的文件。
4. 重新预览相同范围。若仍有阻塞，停止清理，保留报告以便排查。

若要检查受管工具版本，运行 `python3 scripts/provider_manager.py doctor --scope user --format text`。
若提示 `catalog_digest` 不匹配，当前工具清单与仓库版本不同。不要手改回执。

### 单独重装外部技能

先确认安装来源。根安装器不会自动恢复[外部技能清单](EXTERNAL_SKILLS.md)中的独立技能。

- **通过 [Skills CLI](https://github.com/vercel-labs/skills) 安装**。以下以全局安装的 `find-skills` 为例。
  先核对技能名和目标宿主。项目级安装要在原项目中执行，并去掉 `-g`。

```bash
npx skills list -g
npx skills remove find-skills -g
npx skills add vercel-labs/skills --skill find-skills -g
npx skills list -g
```

- **通过宿主插件安装**。在原宿主的插件管理器中卸载对应插件。再按插件来源安装新版。
- **手动复制或链接**。将旧技能目录移到扫描路径之外。若是符号链接，只移走链接。
  从原仓库复制或链接新版技能目录。检查目录内是否有 `SKILL.md`。

### 重装音视频环境

只重装两个技能时，可保留现有运行环境。在仓库根目录运行 `python3 external-projects/media.py verify`。
默认校验只覆盖四个基础仓库和视频 Node 依赖。曾使用[可选视频工具](external-projects/README.md#可选视频工具)时，另用 `--repo` 逐项恢复与校验。然后检查下方两个 `doctor` 的结果。

如需从头安装，先停止 VoiceStudio 和渲染任务。检查 `MOUSE_MEDIA_HOME` 的实际路径。
下例适用于 macOS 和 Linux。先将旧环境改名备份。备份包含模型、语音数据和外部仓库的本地修改。

```bash
media_root="${MOUSE_MEDIA_HOME:-$HOME/.local/share/mouse-skill/media}"
printf '%s\n' "$media_root"
```

核对路径确实指向音视频专用目录。仅在旧目录存在时执行下一行。

```bash
mv -- "$media_root" "$media_root.backup-$(date +%Y%m%d-%H%M%S)"
```

重新安装 HyperFrames、Remotion、GPT-code-video-skills 和 VoiceStudio。
Windows 在 PowerShell 中先备份对应目录，再将以下命令中的 `python3` 换成 `py -3`。

```bash
python3 external-projects/media.py setup
python3 wuyong-voice/scripts/voice.py setup
python3 external-projects/media.py verify
python3 wuyong-vedio/scripts/media.py doctor
python3 wuyong-voice/scripts/voice.py doctor
```

`setup` 不下载语音模型。按[语音说明](wuyong-voice/SKILL.md)恢复或下载所需模型。
服务未启动时，语音检查可能显示 `server_error`。启动服务后再验证合成。
确认数据完整后再处理旧备份。

### 确认新技能生效

重新打开 Codex 和 Gemini 会话。确认两端均能发现 `wuyong-vedio` 和 `wuyong-voice`。
若仍加载旧版，先检查项目中的 `.agents/skills` 和 Gemini 的 `~/.gemini/config/skills`。
这些位置可能有优先级更高的同名副本。

## 相关文档

- 项目执行规则（权威事实源）：[`AGENTS.md`](./AGENTS.md)
- Claude Opus（Claude Code）宿主入口：[`CLAUDE.md`](./CLAUDE.md)
- Gemini（Gemini CLI / Antigravity）宿主入口：[`GEMINI.md`](./GEMINI.md)
- 自定义 Skill 规范：[`CUSTOM_SKILL_SPEC.md`](./CUSTOM_SKILL_SPEC.md)
- 公开版本注册表：[`wuyong-skill-versions.md`](./wuyong-skill-versions.md)
- Wizard 六职责：[`wuyong-task-wizard/SKILL.md`](./wuyong-task-wizard/SKILL.md)
- 架构投影：[`WUYONG_SKILL_CLUSTER.md`](./WUYONG_SKILL_CLUSTER.md)
- 工程地图：[`docs/project-map/README.md`](./docs/project-map/README.md)

## 验证

Linux、macOS 与普通 POSIX 工作区使用人工维护的正式入口：

```bash
python3 scripts/run_all_checks.py.source --mode full --format json --summary-only
```

Windows SafeNet 工作区使用受保护正式入口：

```powershell
py -3 scripts/run_all_checks_protected.py --mode quick --format json --summary-only
```

其余确定性校验命令：

```bash
python3 scripts/validate_skills.py
python3 scripts/wuyong_skill_versions.py verify
python3 scripts/validate_skill_capabilities_source_adapter.py.source
python3 scripts/build_internal_module_registry.py --check
python3 scripts/build_skill_capability_registry_source_adapter.py.source --check
```

`scripts/run_all_checks.py` 仅是内部 SafeNet 受保护执行镜像，不是独立的用户正式入口。

计划、worker 输出、cache 或 checklist 不是 PASS 证据。`partial|blocked|unverified|waived_by_user` 不得写成 `pass`。


## 本地音视频

Codex 与 Gemini / Antigravity 共享 `~/.agents/skills`。用 `wuyong-vedio` 制作或分析视频，用
`wuyong-voice` 合成旁白。安装公开技能后，按[音视频运行环境说明](external-projects/README.md#音视频外部仓库)
单独准备所需引擎。普通安装不下载模型或媒体仓库。
本地素材成片和原片配音使用 [双时间轴命令](wuyong-vedio/SKILL.md#本地素材成片与原片配音)，
依赖 Python 3.11+、jsonschema 4、FFmpeg 和 ffprobe。语音合成与转写只用[本地 VoiceStudio](wuyong-voice/SKILL.md)。
可[检索公开素材并登记宿主图片](wuyong-vedio/references/assets.md)，用同一分镜混剪图片和视频，
也可[生成可编辑的多镜头工程](wuyong-vedio/references/projects.md)。
需要三维镜头时，可用[外置 Blender 与 Poly Haven](wuyong-vedio/references/blender.md)。
[可选视频工具](external-projects/README.md#可选视频工具)支持按仓库检出。用 `python3 external-projects/media.py setup --repo camera_shakify` 准备手持轨迹。
[导入本地拟音](wuyong-vedio/references/timeline.md#导入已核听的环境声与动作音效)无需模型。MMAudio 产物仅限已确认非商业用途的流程。
普通安装不安装 Blender。未找到程序时，二维成片、配音和影片分析仍可使用。
