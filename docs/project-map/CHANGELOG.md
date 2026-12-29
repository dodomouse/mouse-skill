# 工程地图变更记录

## 2026-12-29 Wizard 按需核对证据

wuyong-task-wizard 4.43.0 补充同一前提重复失败、原入口复验、代理反证、外部操作对账和效果对照的证据要求。安装副本用文档命令核对测试发现与实际验证的边界。Agent Context 自测分开验证业务地图校验器缺失与投影已过期两种情况。保持默认启动和原有授权不变。

## 2026-12-29 可选视频工具与拟音

wuyong-vedio 0.6.0 支持手持镜头、拟音导入和按画面切点同步。wuyong-voice 0.3.1 补充纯人声对齐和分轨交接说明。新增 11 个可选源码仓库，保留原有默认安装范围。

## 2026-12-29 视频分镜与复核

wuyong-vedio 0.5.0 在 workbench 增加镜头目的、试拍选择、同主体对照和复听提示。保留原有渲染、计时和缓存行为。

## 2026-12-25 双母带秒级重烧字幕、单镜增量缓存、三轨配乐闪避与离线分镜工作台

Vedio 升至 0.4.0。`compose` 与 `autopilot` 默认双母带交付 `film_clean.mp4` 与 `film.mp4`，新增 `reburn-captions` 基于纯净母带零 TTS/零浏览器、`-c:a copy` 重烧单/双语字幕及 4 套样式预设；新增 `bgm.py` 本地授权配乐与显式 `ambient_pad` 环境铺底三轨采样级闪避混音、`soft_dip` 镜内黑场过渡与 `cover.png` 定格封面；新增 `--reuse-from` 旁白与画布镜头内容寻址增量复用、`external_clip` 外部视频混排、`9:16` 竖屏原生排版，以及 `workbench` 离线 CSP 分镜工作台与 8 维补镜提示单导出。同步结构、逻辑和业务地图。

## 2026-12-25 一句话生视频、自动语音服务与采样级音画质检

Voice 与 Vedio 升至 0.3.0。Voice 解锁本地 7 类 VoiceStudio 引擎与 `instruct` 控制，新增 `--strict-voice` 音色核对、`align-takes` 一键词时码生成及 `--auto-serve` 离线自动启停回收。Vedio 新增 `autopilot` 一句话生片管线、`canvas_renderer` 无头浏览器逐帧程序化动画（含真实产品图 HUD 引线与声学计数器）、`sfx_synth` 确定性音效合成、单/双行双语 SRT 烧录、`shot_plugins` 外置镜头插件与 `qc` EBU R128 响度归一化及抽帧拼图质检。同步结构、逻辑和业务地图。

## 2026-12-22 可选三维镜头

Vedio 0.2.0 增加 Blender 探测、三种场景、逐帧校验和 Poly Haven CC0 资产登记。
素材下载增加显式服务商条款确认和限定域名与地址段的 TUN 选项。同步结构、逻辑和业务地图。

## 2026-12-22 公开素材与多镜头剪辑

Vedio 0.2.0 加入素材检索、许可与回执校验、署名清单和五类镜头。FFmpeg、HyperFrames 和 Remotion
共享新片时间轴。同步结构、逻辑和业务地图。

## 2026-12-22 本地语音与视频双时间轴

Wizard 4.42.0 支持原片配音双路由。Voice 和 Vedio 升至 0.2.0，配音统一使用本地 VoiceStudio，
新增逐句测时、转写、原片限时配音、静态图成片、混音、字幕和解码验收。同步结构、逻辑与业务地图。

## 2026-12-21 精简任务与恢复入口

- Wizard 4.41.1 合并默认配置，专项操作指向既有说明。委派参考使用路由返回的偏好，移除重复的解析示例。
- 三种宿主前缀下的 README 拼写小改不再多请求助手、地图和检索。路由复用同一份地图选择结果，保留复合任务和权限检查。同步结构、逻辑与业务地图。
- Resume 0.6.1 合并恢复与只读校验说明，明确省略任务号时 `validate` 校验项目全部快照，`resume` 才选择一个候选。恢复逻辑不变。

## 2026-12-21 多个外部工具的卸载

修复受管工具总大小超过 1 GiB 时整批卸载受阻的问题。卸载器按已核实的工具目录分别计算大小。
`test/test_uninstall.py` 覆盖合计超限、单个目录超限和整棵目录的条目上限。

## 2026-12-21 音视频制作与内容分析

新增 wuyong-vedio 和 wuyong-voice，公开技能从 11 项增至 13 项，Wizard 4.41.0 同步多宿主路由。
四个外部 Git 项目由独立锁文件和安装器管理。验证入口为 external-projects/media.py verify、
两项技能的自测及本地渲染、分镜和语音合成测试。

## 2026-12-03：非 trivial 任务默认启用多 agent（Wizard 4.40.0）

- 背景：`15c2926` 曾要求每次 Wizard 激活都启用 helper，`b648305` 改为按条件触发；条件规则只写在懒加载的 `temporary-delegation.md`，而 Codex `spawn_agent` 要求用户或 skill 明确要求 sub-agent，导致三个宿主上实际几乎不派生 helper。
- Wizard 入口 `SKILL.md` 直接写明：非 trivial 任务在 initial scope 后至少起 1 个宿主原生 helper，本条即宿主所需授权；trivial、用户拒绝或宿主不可用时单 Agent。`temporary-delegation.md` 的加载条件改为每次非 trivial 激活，并列出 Codex、Claude Code、Gemini CLI 与 Antigravity 的真实子代理工具。
- 路由引擎新增 `nontrivial_default_helper`、`single_agent_requested`、`review_self_fallback_due_to_opt_out`、`minimum_helpers_for_this_activation` 与 `host_tool_bindings`；多 agent 请求与单 Agent 退出改为按子句识别（`_explicit_parallel_requested`、`_single_agent_opt_out_requested`、`_explicit_helper_term_requested`）：覆盖 “多agent”“多代理”“子代理”“subagent”“multi-agent” 等写法；请求前有否定词判为中性，主题词、故障描述与引号内文字（“多代理商”“subagent_runner”“不要 agent 化”“派生子 agent 失败”）不算偏好；先压缩空白，长输入保持线性；hard real-parallel 优先于退出；退出时强制评审降为 self-review，用户明确要求独立审查或评审 policy fail-closed 时除外；已存活 helper 计入默认 1 个。Managed Workflow 的 worker 规则不变。
- `parallelism_activation_contract.py` 前置常量改为 `MINIMUM_DECISION_OPPORTUNITIES`（trivial 也需至少 1 个 opportunity 才能作决策），trivial 任务可用 `spawn_overhead_not_worth_it` 回退单 Agent，非 trivial 仍不可。Capability schema 与 Wizard capability 新增 `nontrivial_task_default`、`minimum_helpers_per_nontrivial_activation`、`single_agent_opt_out`，`default_action` 改为 `spawn_minimum_helper_unless_trivial`。
- 宿主适配：`AGENTS.md` 同步规则；`CLAUDE.md` 用 `@AGENTS.md` 导入权威规则并写明 `Agent` 工具；`GEMINI.md` 区分 Gemini CLI（同名子代理工具、默认只读 `GEMINI.md`）与 Antigravity（`invoke_subagent`），并说明官方文档未列出 `image-generator` 子代理类型。
- 偏好识别修复：路由引擎新增 `parallelism.agent_preference`（`none|single-agent|multi-agent|hard-real-parallel|conflicting|unclear`）与 `parallelism.preference_model_judgment_required`；同一消息既拒绝又请求（硬性真实并行除外）判为 `conflicting`，仅出现带否定或单 agent 字样的委派名词判为 `unclear`，二者不置 `single_agent_requested`、不产生 `explicit-user-request`，交模型按用户最新、最明确的指令判断。修复三处高危误判：停用、禁用、弃用、关闭、避开、绕开、跳过、去掉、停止、取消等否定动词不再算多 agent 请求——只在子句开头接 agent 名词时视为拒绝（`_ZH_NEGATING_VERB_DIRECTIVE_PATTERN`，如“停止使用 helper”“修复 bug，停用子代理”），句中出现为任务主题（“支持禁用子 agent”“修复调度器提前停止子 agent”）；只有紧贴请求前（可隔再/继续/掉/去）时才吞掉该请求（`_ADJACENT_NEGATING_VERB_PATTERN`），如“跳过测试用多 agent 修复”仍为 `multi-agent`；否定词在前的双重否定（“不要关闭子 agent”“不停用子代理，而是用多 agent”）不算拒绝；挂起、复用、公开不再算请求；引号剥离新增 `'...'` 与 `‘...’`（撇号不受影响），硬性真实并行改按剥离引号后的文本判断，只有紧贴其前的否定（“不必须真实并行”）使其不计，“不要降级必须真实并行”仍为硬性要求；helper 固定短语加词边界（reuse、pause、respawn、`helper_runner` 不再命中），同一子句逐个检查全部匹配。补充 “do not spawn a subagent”“without a helper”“stop using subagents”“I don't want to use subagents”“用单代理修复…” 等拒绝写法，英文 that/when 等从句里的 without 不算拒绝；“启用子 agent 后”等时间描述、“不过多”“但凡”等词内片段、“instead of”“与其”不再误判为请求，“一个代理”（可能指 proxy）与后接“的”的 agent 名词不再按单 Agent 或 `unclear` 处理；单 Agent 或 `conflicting` 时 helper 词不再使 `parallelism.explicit_hint` 为 true。
- `GEMINI.md` 更正 Antigravity CLI 的 Skill 发现路径：`agy` 1.5.16 起读取 `~/.agents/skills` 与 `~/.gemini/config/skills`，不读 `~/.gemini/skills`，因此 Antigravity 使用 `--scope user`。
- 同步 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md`、`WUYONG_SKILL_CLUSTER.md`、版本注册表、外部集成 owner 版本与能力注册表。

## 2026-11-25：移除 `wuyong-answer-html` 及 `answer-me-with-html` 上游快照

- 删除根级公开 Skill `wuyong-answer-html`、`3rd-project/answer-me-with-html` 固定源码快照与 `.upstream.json` 清单、`scripts/update_answer_html_snapshot.py` 及其快照回归测试。
- 从版本注册表、能力元数据注册表、外部技能整合清单（现役来源 `9 -> 8`）、Wizard 激活归一化与路由分支移除 `wuyong-answer-html` / `answer-html` 现役条目；公开可安装 Skill 由 12 个减为 11 个。
- 同步更新 `3rd-project/README.md`、`EXTERNAL_SKILLS.md`、`README.md`、`WUYONG_SKILL_CLUSTER.md` 及 `docs/project-map/{README,CODE_STRUCTURE_MAP,CODE_LOGIC_MAP,BUSINESS_FUNCTION_MAP}.md`；验证入口涵盖 `scripts/validate_skills.py`、`scripts/wuyong_skill_versions.py verify`、`scripts/validate_skill_capabilities_source_adapter.py.source`、`scripts/build_skill_capability_registry_source_adapter.py.source --check` 与 `scripts/run_all_checks.py.source`。

## 2026-11-25：Codex、Claude Opus 与 Gemini 三宿主统一适配（Wizard 4.39.0）

- 根安装器、平台脚本、12 个公开 Skill 子安装器、卸载器、遗留可见技能迁移器与版本检查器新增 `claude-home`（`${CLAUDE_CONFIG_DIR:-~/.claude}/skills`）与 `gemini-home`（`${GEMINI_CLI_HOME:-~/.gemini}/skills`）范围，保留 `user`（`~/.agents/skills`）跨宿主默认根与 `codex-home`；副作用探针补充 Gemini 宿主配置快照比较。
- 新增根级 `GEMINI.md` 宿主规则入口，与 `CLAUDE.md` 并列绑定至唯一共享执行规则事实源 `AGENTS.md`；模型基线 `optimized_for` 与 capability schema 扩展为 `gpt-5.6-sol`、`claude-opus`、`gemini`、`stronger-successor-models` 及 `supported_hosts: [codex, claude-code, gemini]`。
- Wizard 激活解析器补齐全部 12 个公开 Skill 归一化目标，并与路由引擎同步支持 `$wuyong-*`、`/wuyong-*`、`@wuyong-*` 多宿主显式调用前缀，排除文件路径误匹配；`wuyong-image` 0.2.0 声明三宿主原生生图与看图工具映射。
- `secure_control_file.py` 的 POSIX 路径遍历对中间祖先目录优先采用 `O_SEARCH | O_DIRECTORY | O_NOFOLLOW`、目标父目录保持 `O_RDONLY` 以持有 `flock`，兼容 Codex、Claude Code 与 Gemini/Antigravity 在 macOS Seatbelt 沙箱下对 `/private` 等祖先目录的仅遍历权限；Session Store 自检补充沙箱 `EPERM/EACCES` 非法字节符号链接探测的诚实跳过分类。
- 同步 12 个公开 Skill 版本、能力注册表、架构投影、Context Cost 基线与 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md`。

## 2026-11-12：仓库精简与一致性修复（Wizard 4.38.0）

- 退役路由不可达的 `wuyong-chrome-access` 内部 Module 及其两个压力场景；浏览器任务由受管 Moli 与已授权宿主浏览器承担。注册内部 Module 由 8 个减为 7 个。
- 同步 15 对已分叉的 `.source` 成对文件，新增覆盖全部成对文件的 `source-pair-consistency-check`；两对有意不同的入口登记在 `registry/source-pair-exemptions.json`。
- Quick 检查不再运行串行的 Provider 事务聚合自检，Full 保留；`validate-skills`、`docs-list` 与成对文件自检接入 Full。检查计划摘要、源码绑定和受保护镜像已重新签署。
- 仓库只维护 `main`：删除 Forward Sync 工具及其自检，CI 只在 `main` 触发。删除无引用脚本、失效的会话续期自检、历史发布说明、`output/` 与 `playbooks/`。
- 改正 Archify 的许可证（Apache-2.0）与固定版本陈述，以及 `CLAUDE.md`、`tools.md` 的过期内容；补齐结构地图中的公开 Skill 清单与版本，固定同步工具的映射数量改为实际的 11 与 12。
- 修复 Wizard 三平台自检仍要求已迁出的 natural-prose 文件的问题，以及 `test_repository_contracts.py` 就地编译在上游快照里留下缓存文件的问题。

## 2026-11-12：移除 force push 与 PR 的永久禁令（Wizard 4.37.0）

- Wizard、Router 与 Policy 改为核验 force push、PR 创建各自的当前用户明确授权；普通 push、publish 或序列化布尔值不能代替。
- 保留命令变体检测、新分支授权、Scope、路径和凭据保护；同步能力元数据、回归和当前逻辑/业务地图。
- 目录拓扑与事实源归属未变化。

## 2026-11-11 外部来源更新

- 更新 Graphify 0.9.106、Archify 固定修订、Diagram Design 2.6.153、shuorenhua 2.7.0、Humanizer 4.0.0，以及 Answer HTML 和 CLI-Anything 的后续完整提交。
- 同步归档、源码快照、冻结依赖、运行身份、安装合同与来源许可；Archify 当前为 Apache-2.0。
- 接入 PlantUML 文本导入和显式中文修订清单；CLI-Anything 内置资源与未变的外置 Codex Skill 分别保持精确来源身份。
- XERJ rc.101 因私有组件来源与单向格式升级保持待采用，现役 rc.100 不变；参考上游仅刷新审查记录。
- 修复 macOS Bash 3.2 的自测启动兼容，保留原有 Python 与路径安全检查。


## 2026-11-11：Moli 外置浏览器（Wizard 4.35.0）

- Moli 1.1.23 加入统一 Provider 安装事务，固定六平台归档、来源提交、二进制身份、双许可证和发行资源；保留四、五工具历史组合的升级与卸载兼容。
- Wizard 浏览器任务优先使用受管 Moli fetch/CDP，保留显式浏览器与现有登录态选择；不可用或不兼容时报告并回退已授权宿主。
- 新增临时状态、目录身份保护、输出/时间预算和进程清理检查；真实 JS 页面与 CDP 导航验证和跨平台 E2E 合同同步，不新增公开 Skill 或 Module。

## 2026-11-06：合并三份中英文编辑材料（Less AI Tone 0.3.0）

- 固定 shuorenhua 2.6.1、humanizer 3.1.0 与 Humanizer-zh 2026-09-23 修订，保留各自 MIT 署名和来源摘要；通过原创参考和本地离线核验接入已有技能。
- 新增有界英文表达候选，强化数值比较关系、计数单位和闭合文首元数据的字面保护；作者立场、交付承诺、来源归属与语义盲区仍须结合上下文复核。
- 不新增公开 Skill、插件或模型服务，不改变既有 Lieflat 固定资源及其许可；平台自测覆盖四套行为与来源检查。

## 2026-11-06：接入 lieflat 外部诊断与语义判据（Less AI Tone 0.2.0）

- 将用户指定的 lieflat-less-ai-tone 固定到提交 `53160078a04926d98de57a233549612d1b89bdc9`，仅携带独立运行所需检测源码、语义判据和许可证；保留 CC BY-NC 4.0 署名及非商业边界。
- 新增只读单篇适配器和完整性核验，组合既有 mouse-writer 修订保护；不安装上游 Skill、不增加 Provider 或确认流程，不用诊断指标作为文稿质量验收。
- 补充语义判据的原创适配说明、来源维护与测试，公开技能仍为 11 个，内部 Module 仍为 8 个。

## 2026-11-06：独立去 AI 味技能与自动文字输出集成（4.33.0）

- 新增 `wuyong-less-ai-tone` 0.1.0，将已有 mouse-writer V2 自然表达适配、只读诊断和修订保护迁为独立技能。
- Wizard 文字输出默认应用表达约定，文稿生成、润色和去 AI 味任务按需发现技能；保留结构化输出、原文和工程证据边界，不增加任务生命周期或诊断门禁。
- 公开可安装技能增至 11 个，同步版本、能力、调用归一化、安装清单和工程地图；内部 Module 数量保持 8 个。

## 2026-11-05 — 本机覆盖安装兼容修复

- 普通五 Provider 跨版本升级按旧安装已绑定的 metadata 保存回退合同，保留显式合同来源及摘要检查。
- code-review-graph 固定 setuptools 82.0.1 构建依赖，使 Python 3.14 可从锁定的 watchdog 6.0.0 源码离线构建。

## 2026-11-05 — 全量外部应用更新

- Archify 3.2.0 与 Answer HTML 0.5.11 同步完整快照及分发内容；兼容规则仅放行已核对版本。
- Graphify 0.9.102 同步冻结依赖、轮文件载荷身份和文档桥接适配器 1.1.3；XERJ rc.100 同步六平台归档、可执行文件摘要和 Cargo 锁。
- Code Map 1.8.1 修复 Python 相对导入漏项，保留未解析候选与来源边界。
- Wizard 4.32.1、Answer HTML 0.1.3、Diagram Designer 0.9.1 同步版本与能力索引。
- 刷新所有现役外部来源审计与人工可选目录；未发布提交和退役集成不启用。平台执行与视觉质量按实际证据报告。

## 2026-11-04 — 默认安装 Diagram Design 外部资源

- 固定 2.6.141 的官方提交与归档、文件摘要，默认安装到独立隐藏资源根。
- 总安装、独立 Wizard 安装、check/plan、离线输入与受管卸载接入；不改变五 Provider 集合。
- Diagram Designer 0.9.0 按需引用设计参考，Archify 保持默认工程图渲染职责。
- Wizard 4.32.0 同步能力索引和三张地图；上游资源不注册为公开 Skill。

## 2026-10-21 — Wizard 自动保存任务节点进度

- Wizard 4.31.0 在每个节点完成后自动调用 `node-complete`，同一任务复用独立目录。
- Context 默认每任务 10 MiB，按实际字节裁剪最早记录，保留最新摘要并报告裁剪数量。
- Session State v2 保存节点历史和容量设置；有效 v1 状态在下一次 checkpoint 升级。
- 同步执行规则、路由、测试、能力登记和三张地图；最近三组保留及归档失败降级规则保持有效。

## 2026-10-20 — 移除 Harness² 集成

- 按用户要求移除 Harness² 上游快照、独立工具适配器、安装与更新脚本。
- 清理 Wizard 实验路由、条件引用、能力登记和当前工程地图；Wizard 更新为 4.30.0。
- 日常工程能力和五个必需 Provider 保持原有职责；独立 Harness² 安装及原始工程保留。

## 2026-10-20 — 接入 Harness² 独立基准实验工具

- 固定用户指定 Harness² 工程完整 114 文件快照，保留提交、全树身份及各许可证。
- 新增独立 CLI、可复制安装、WSL 调用和实验目录隔离；上游实现保持原样。
- Wizard 4.29.0 按明确实验操作生成调用计划并要求实际执行，普通任务和介绍讨论不触发。
- 普通 Skill copy 安装通过 `HARNESS2_TOOL_ROOT` 使用独立工具，不扩展五 Provider 必需事务。
- 更新三张地图及能力元数据；真实模型基准结果与无模型 Demo 的验证证据分别报告。

## 2026-10-18 — 接入 xerj 本地检索

- xerj 以固定官方发行包加入统一 Provider 安装事务，保留版本、提交、许可证和各平台摘要。
- Wizard 增加相关任务的自动本地检索，使用受管入口、有限索引范围与短生命周期服务。结果保持候选性质；失败明确降级。
- 更新三张工程地图、安装说明、条件引用和能力投影；Wizard 版本为 4.28.0。平台执行状态以真实验证回执为准。
- 兼容旧四工具安装与缓存升级，保留失败恢复和卸载归属检查；显式历史回滚跨 Provider 集合变化时在写入前拒绝。
- 修复本轮同步暴露的 APFS 目录身份误判：事务目录以设备、inode、目录类型识别，文件仍检查链接数。异常事务原样保留为诊断产物，正式投影同步恢复通过。

## 2026-10-14 — 更新外部工程固定版本

- Archify 更新为 3.1.0，完整源码、固定提交归档和兼容解析合同同步更新；保留既有版本识别。
- Graphify 更新为 0.9.90，冻结依赖、发行包摘要、文档桥接身份和适配器 1.1.2 同步更新。
- Answer HTML 0.1.2 同步上游 0.5.3 完整源码和分发 bundle；Wizard 更新为 4.27.2。
- 三张工程地图投影当前版本。新增上游图形类型尚未接入本地自动路由，跨平台和视觉质量验证单独报告。

## 2026-10-10 — 清理退役外部依赖集成

- 外部能力注册表和安装事务只保留 CLI-Anything 兼容依赖。移除退役依赖的探测、安装计划、私有环境和运行检查。
- 移除退役依赖的版本检查目标、卸载探测及循环运行结果中的专用字段；独立安装不受影响。
- CI 和验收回执按现有依赖核对。通用中断恢复测试改用 CLI-Anything，保留事务恢复和文件归属检查。
- 旧事务含已退役的 Provider 时停止恢复并保留现场。回归测试覆盖回执发布、归属标记释放和锁释放三个中断点。
- 同步安装说明、工程逻辑图、业务能力图和版本索引。Wizard 更新为 4.27.1，Workflow Runtime 更新为 3.7.3。


本文件只记录会改变代码结构、执行链、业务能力或地图事实的仓库变更。它是地图事实账本，
不是每次普通修改的强制流水账、release note，也不替代 Git 历史。

## 2026-10-08：正式发布升级与适配（4.27.0）

- 固定 Graphify 0.9.80、code-review-graph 2.3.9、CodeGraph 1.6.2、Archify 3.0.1 的发布来源、完整性身份及依赖锁；升级仍通过候选安装、兼容核验和保留上一代的组合激活。
- CRG 建图保留结构化完成状态，不把部分解析或后处理失败登记为成功；CodeGraph 保留新版精确节点与关系，普通索引不依赖测试符号。
- 修复跨适配器与 Skill 版本升级：管理阶段按旧安装自身身份核验并保存回退快照；普通执行继续要求当前适配器。回退健康检查排除未绑定字节码，提交前碰撞拒绝可完整回退。
- Archify 适配原生 doctor 与 guide 输出，继续关闭自动更新；完整快照可用只读本地 Git 对象核对来源，兼容解析返回实际已验证提交。
- Answer HTML 0.1.1 同步上游 0.4.15 完整源码和 bundle，保留 cwd/output 默认路径及显式路径优先。简明技术中文 0.2 和 CLI-Anything 0.4.0 无新正式发布，保持固定版本。
- 更新三张工程地图、版本及能力投影；实际安装和验证结果以本次任务回执为准，跨平台及浏览器视觉导出不冒充已验证。

## 2026-10-08：独立简明技术中文 Skill 与 Wizard 集成（4.26.0）

- 新增 `wuyong-simplified-technical-chinese` 0.1.0，公开可安装 Skill 从 9 增至 10。
- 固定吸收上游 0.2 完整 Git 树；保存 MIT 与 CC BY 4.0 许可证、提交身份及完整性清单，提供事务同步与失败备份保留。
- 独立安装包含只读 checker、原始规范与词表；Wizard 为中文技术文稿按需发现该能力，保留自然表达与事实修订保护，不新增生命周期或诊断门禁。
- 同步结构、逻辑、业务地图、注册与安装投影；验证入口包括新 Skill selftest、snapshot 故障注入测试、route/activation 测试与仓库 full checks，实际结果见任务验证记录。

## 2026-10-08：独立 Answer HTML Skill

- 新增 `wuyong-answer-html` 0.1.0，公开可安装 Skill 从 8 增至 9；显式调用归一化到同一 Wizard 生命周期。
- 固定吸收 answer-me-with-html 0.4.14 的完整 Git 提交树和 MIT 许可证，提供本地 checkout 同步、完整性核验及独立分发 bundle。
- 本地适配器实现 cwd/output 默认输出、显式文件/目录优先、patch 原位修改与输出旁状态；关闭默认联网更新和浏览器启动。
- 注册、安装投影、路由和对应真实渲染/快照完整性测试同步。

## 2026-09-19：合入文章自然表达与修订保护（4.25.0）

- 从 mouse-writer V2 提炼五类中文表达聚集检查、Markdown 保护和词法锚点，作为 Wizard 自带的未注册标准库 package；不迁入完整工作台、SQLite 或外部模型依赖。
- 文章生成、技术说明、介绍文案和明确去 AI 味任务默认读取条件 reference；按段落含义改写，不全局禁词、不虚构经历，不删除工程验证与风险信息。压缩入口中的重复说明，保持上下文预算和全部边界。
- 只读 `check` 给出精确位置与截断信息；`compare` 按顺序比较字面保护，覆盖常见中英文单位、代码、引用、链接及显式事实段。语义事实一致性与真实文风收益仍为 unverified，不提供作者身份判断。
- 更新三张工程地图、条件指针、版本与能力派生索引、三平台安装自测和原生测试入口。27 项回归和 macOS 正式安装副本验证通过；独立审计补齐复合单位、链接边界和默认只读行为。完整验证结果由本次任务报告记录，Windows/Linux 原生执行不冒充已验证。
- 本次未提交；公开 Skill/内部 Module 数量和 Wizard 唯一生命周期不变。

## 2026-09-17：Wizard 通用归档故障降级与 Windows 原子替换修复（4.24.3）

- Session Store 与 Scope 临时文件保留目标扩展名，修复本机可复现的同目录 `.tmp` → `.json` WinError 17；保留原子替换，不以覆盖复制削弱持久化。
- 通用归档在创建、checkpoint、finish、根/锁或清理失败时返回结构化降级结果，宿主停用本任务 Store 并继续已授权工程执行；归档失败不冒充保存成功、不覆盖验证结果。
- Scope、Policy、Verification 与 Managed canonical persistence 约束保持不变。更新逻辑图、业务图及入口合同，结构图同步说明归档边界；结构拓扑未变。

## 2026-09-17：Wizard 历史异常不再阻断新任务（4.24.1）

- Session Store 将历史归属/完整性检查失败与实际清理失败分开：异常历史及无法验证的 pending prune 原样保留、返回 `history_warnings`、排除最新三组计数；新任务和健康当前会话可以继续。
- 显式更新异常当前会话、当前持久化、根/锁安全和已验证清理执行失败仍阻断；清理前只读检查候选树并重核目录身份。
- 同步入口规则、版本、运行投影和能力摘要；更新逻辑图与业务图。模块拓扑未变，结构图不变。本次未提交。
- 定向 Session Store 回归通过；完整验证结果由本次任务报告记录。

## 2026-09-07：本机安装与卸载入口

- 复用已有根安装器，补齐 `install.bat`、`uninstall.bat` 和 `uninstall.sh`；安装脚本增加无写入的帮助入口，Windows 适配保留在 `.bat` 与 PowerShell 脚本内，既有 macOS/Linux 安装分派不变。
- 卸载脚本调用同一 Python 实现，按用户选择的安装根处理 `wuyong-*` 技能与有完整安装记录的私有配套软件；预览不写入，未知内容保留并明确报告。源码目录、无关技能、共享 Python/Node/uv 和独立安装的第三方工具不属于删除目标。
- 技能链接只移除链接自身；实际目录复用已有内容及文件身份检查，拒绝目录内的未知链接、来源不明的软件与仍被其他安装根使用的共享配套软件。
- 同步更新三张工程地图与 README。Windows 入口的 5 项定向测试通过；POSIX 脚本的 Bash 语法和帮助检查通过，本次未做 macOS/Linux 原生安装验证。Windows 本机旧技能已卸载，8 个当前技能与必需配套软件标准安装成功，版本核对及八项实际能力通过；卸载定向安全回归结果由本轮实际运行记录保存。
- 本次修改尚未提交；四个配套软件的固定版本、锁文件及公开技能集合保持不变。

## 2026-09-07：macOS 原生验收与必需产物核验

- 新增真实安装组合 R0–R4 恢复驱动，复用正式 Manager 故障点、历史快照暂停点、进程树边界及根安装器恢复；不新增安装状态机。
- 平台工作流调用真实恢复和严格产物核验，绑定实际源码 tree、宿主/CI 身份、Provider Lock、安装身份及各份文件摘要；缺报告、SKIP、缺能力或未执行场景均不能通过。
- 独立副作用比较保存可复算的基线摘要和当前快照；诊断上传与成功判定分离。
- doctor 的真实回执原先引用退出时删除的临时产物；增加内部 CLI 的可选持久产物目录，验收调用保留并严格核验握手产物，日常默认临时行为不变。
- macOS 实装复现 uv 持久 sdist 缓存目录链接阻碍清理身份登记，改为 uv 自身管理的操作期私有缓存，保留全部路径、摘要和未知残留保护。E2E 自有临时目录规范化及 POSIX 链接清理同步修复。
- 地图影响：更新结构与验证执行流；公开业务能力、Provider 版本与 Lock 不变。验收状态以本轮原始结果为准，未继承无源码对应关系的历史报告。

## 2026-09-06：继续验收中的缓存互斥、探针与安装恢复修复

- 后续完整检查暴露 Provider 提交后验证失败时缺少已登记清理身份：固定私有目录提前登记，执行期持有身份保护，逐个成功验证只推进同一受限输出清单；失败不采纳未知内容。新增 18 项与既有 67 项定向回归通过，完整验收另行绑定最终源码。
- 原正式阶段验证中断场景进一步复现：成对回执和身份正确，但预建空目录不符合既有诊断读取合同。发布失败回执前按原身份精确清理未使用目录，正式恢复兼容已释放的旧诊断；只读识别不写入，未知内容保持拒绝。新增 20 项及相关 18 项回归通过，原失败整段和最终完整检查另行验证。
- Windows 后台进程判定改为完整 Job 成员、持有句柄的即时退出信号及稳定成员复核，未知情况仍保守拒绝，保持既有树终止及等待预算。正式 21 项测试通过；此前失败缺少当时成员证据，2920 次诊断未复现，未将历史失败改判为误报。
- 已通过正式 capability 同步与 registry 生成入口更新 containment 的派生摘要；实际差异仅为源码摘要及同步、生成时间，能力、版本、路由和验证集合不变。
- Full 检查在单项非 PASS 完成时即时输出已有的有界且 JSON 转义的错误尾部；安静模式、成功输出、调度和最终判定保持原语义，相关正式回归通过。
- 缓存锁只在独占新建时初始化，锁内复核身份并读取标记；保留坏标记，修复 Windows 并发读写在加锁前失败及误覆盖标记。
- Windows 副作用探针编码查询命令，保持原匹配覆盖并避免并发探针互相误报。
- Manager 中断自测使用既有 180 秒等待预算及进程树有界收尾；修复完整检查 3000 秒预算对应的受保护源身份与派生摘要。
- 完整自测暴露 Skill 提交后的暂存完整清单过期：恢复清理改为从历史清单与固定认领投影残余内容，保留逐项身份及未知内容保护；多 Skill 提交中的备份保持既有提交阶段，覆盖部分提交和重复回滚窗口。
- 原故障点复验进一步发现历史快照恢复消费自身载荷后仍要求完整旧清单的问题；已提升快照与提升前候选的恢复按固定目标身份解释合法移动，保持原始清单与普通读取的完整性要求，覆盖逐项恢复中的再次中断。
- 阶段验证：首轮完整检查自然结束为 112 PASS / 1 FAIL，all-skill 通过；失败由普通文件最小事务复现。第二版 Windows 标准安装、五类场景 58 步审计及缓存保护检查通过。Skill 暂存与历史快照恢复新增 57 项回归通过，连同预算及缓存回归共 67 项通过；完整验收及平台结论以本轮正式命令证据为准，各版结果不跨源码继承。
- 地图影响：更新 `CODE_LOGIC_MAP.md`；模块拓扑与公开业务能力未变，不更新结构图或业务图。

## 2026-09-05—06：检查点验收中的行尾与失败恢复修复

- 基于 `fabb75ae3c0eb1445c3e961b0b5fcaf40d2fc149` 的本轮工作区修复；验收证据以本轮实际命令为准。
- 冻结依赖目录固定 LF 检出，保持既有 Lock 和包版本；修复 Windows CRLF 导致的原始字节校验失败。
- 失败回执保持不可变并关联既有 cleanup warning，保留双重错误和真实 legacy 回退次数。
- 可核对的未发布失败暂存目录保留为诊断，不参与 active 解析或永久阻断后续事务；未知对象不删除。
- Graphify 的验证 AST 缓存和原子临时路径纳入安装前预算；CodeGraph 禁用非必要的 Node 编译缓存，原有验证上限不变。
- 修复已核对的只读 Git pack 文件清理，使用精确句柄删除并保持失败时属性不变。
- CLI-Anything 改为锁定提交的已核对载荷本地复制，不执行上游安装脚本；Git 长路径配置仅用于单次命令。
- Python Provider 的 uv 安装使用文件复制，受控 Python 子进程禁用字节码缓存；硬链接拒绝和输出预算不变。
- 修复清单发布中断后跨秒重试的时间漂移：私有意图保存对象核对完成时间，重试仍精确匹配原候选及全部摘要；无法重建的旧未发布意图保留并明确拒绝。
- 修复合法未发布缓存暂存的清理重入，区分清理阶段与安装完成要求，保留完整归属核对及未知对象拒绝。
- 完整 Manager 自测使用专属聚合执行预算，普通检查和 Provider 子进程的既有超时规则保持不变。
- 地图影响：更新 `CODE_LOGIC_MAP.md` 的检出、失败留证与恢复事实；结构和公开业务能力不变。

## 记录规则

只有结构、执行链、业务能力或地图事实实际变化时才追加记录，并包含：

- 日期和提交引用；
- 实际变更范围；
- `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md` 的影响结论；
- 实际更新的地图文件；
- 验证命令和结果；
- 未更新某张受影响地图时的具体理由。

普通小型 Bug、注释、文案或不改变地图事实的局部实现修改无需加载全部工程地图，也无需仅为
流程形式追加本文件；由最终 Diff 与任务相关验证提供完成证据。

## 2026-09-04 — 外部 Provider 统一接入与代码审查能力

- 新增 Graphify 0.9.53、code-review-graph 2.3.8、CodeGraph 1.6.0、Archify 2.15.0 的固定
  Catalog、active Lock、兼容矩阵、冻结依赖和无网络 fixtures；四者只作为内部 Provider，不进入公开
  Skill Registry，也不拥有独立任务生命周期。
- `scripts/provider_manager.py` 统一宿主检查、固定 artifact 下载、隔离安装、身份核对、逐个握手、原子
  Provider/Skill 认领、交叉核对与组合恢复；根安装器先完成全部必需 Provider，再从 Registry 安装
  8 个公开 Skill。check、dry-run、doctor、离线缓存和候选检查使用同一 Lock 解析实现；active 与
  candidate 分离绑定，只有显式激活后才更新 active Lock。事务内失败
  自动恢复旧组合，未绑定安全旧回执的独立历史版本回退明确阻断。
- `external_dependency_bootstrap.py` 收敛为 Provider Manager 的纯兼容转发入口，当时的兼容依赖由静态 legacy adapter 保留既有规则，并与四个代码智能 Provider、公开 Skill 共用一次认领和
  回退事务，不再形成第二份安装状态。
- 离线缓存改为 SHA-256 内容地址对象库，并提供 `cache-prepare`、`cache-status`、`cache-verify`、
  `cache-prune` 四个只处理缓存的子命令；安装前把已核对对象物化到事务私有视图。缓存操作租约串行化
  换代、物化和清理；只有连续受控换代中已证明归属、已经退休且没有活动引用的对象及其旁路记录会被
  精确删除，活动对象、未知对象和身份不符对象保留。双槽状态记录支持进程意外退出后的续作。Python
  requirements 改由 active lock 已绑定的冻结文件生成并离线逐字核对，拒绝缓存自造的缩减依赖集合。
  Graphify 0.9.53 的必需离线路径确定性处理代码、Markdown 和 PDF 并保留行或页定位，模型语义增强
  保持可选。
- Graphify、code-review-graph 和 CodeGraph 采用锁摘要派生的短物理目录；Windows 深路径实装回执
  的安装期预算最长为 286 字符，提交后受管树实测最长为 266 字符，并在目标写入前同时核算最终目录与暂存目录的 288 字符互操作上限。
  新增三平台 GitHub Actions 远端执行入口，平台结论必须以对应托管运行记录为准。
- 三平台工作流增加独立只读副作用探针，在根安装前后比较系统 Python/npm 包、持久 PATH、Agent 与
  shell 配置、Git Hook 和 Provider 相关残留进程；比较产物与 Provider Manager 安装回执分开保存。
- Wizard 新增未注册 `provider-hub/` 与可重建 `project-intelligence/`；四个 adapter 只生成绑定运行回执的
  Candidate Bundle。Code Map 1.8.0 接纳实现候选，Business Map 1.5.0 继续独占业务事实与代码业务正式
  关联，联合投影继续复用既有 Graph IR。
- 新增公开 `wuyong-code-review` 0.1.0，直接调用归一化到 Wizard，并提供 DELTA、FULL、TARGETED 的
  Review Run、覆盖率与 Finding 合同；Wizard 4.24.0 增加稳定审查路由。Diagram Designer 0.7 经
  Provider Hub 解析 Archify，同时保留旧 `.wuyong-third-party/archify` 的迁移期兼容。
- 本次同步更新三张工程地图；提交引用与最终真实验证结果由本任务最终报告记录。

## 2026-09-01 — Scope Lock 支持普通非 Git 工作区

- Wizard 4.23.0 将 Scope Session 从 Git-only 前置条件扩展为绑定 `git|filesystem` 的双模式工作区
  证据：有可验证 HEAD 的 worktree 保留 Git baseline、Dirty、HEAD/branch reconciliation 和最终 diff；
  普通目录及 unborn Git worktree 使用递归 content/type/mode/directory/symlink baseline 与确定性 actual
  diff。Session identity、reload、lease、audit 和 Verification binding 都持久化所选 mode，后续 `git init`
  不会改变既有 Session 语义。
- filesystem 扫描只排除工作区顶层 Runtime 自有的 `codex_context`/`codex_artifact` 目录及 VCS metadata；
  嵌套同名源码目录、顶层同名普通文件、空目录、权限、symlink retarget、大小写边界与 protected path
  都进入证据。无法可靠表示的路径、身份、特殊节点及 hard-boundary/VCS metadata 交叉失败关闭；Git 模式
  对显式 hard boundary 做有界物理特殊节点检查，不退化为全工作区递归扫描，并保留既有 Git 进程预算。
- Verification 的无 Session 只读路径现在仅在真实 workspace baseline 可用时执行，并比较 mode-bound
  前后快照；baseline/post-observation 不可用或命令产生写入时不能得到 PASS。Scope final observation
  unavailable 不再被空 changed-file 集洗成 `in_scope`。独立 Review Bundle 仍以 fixed Git diff 为能力边界；
  filesystem workspace 明确返回 inconclusive 并回退到既有 self-review/targeted verification，而不伪装成
  repository identity mismatch。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md` 与当前态 Scope、Policy、
  Verification 文档；公开 Skill 数、内部 Module 数和唯一 Wizard 入口均未变化。Scope 57 项、compact
  Scope、Verification Gate 85+1、两个运行时投影及六项正式 metadata/registry 前置检查均 PASS。macOS
  full 当前为 107 PASS、3 required SKIP、2 FAIL：两个 FAIL 都由任务开始前已 Dirty 的 Archify snapshot
  `3rd-project/archify/integrations/deepseek-harness/lib/index.js` 与 pinned manifest 不一致导致，三项 SKIP 为
  当前环境未执行的 codexmgr 检查；因此全量 Gate 如实保持 partial。未创建分支、commit、push 或 PR。

## 2026-08-29 — Wizard 每次激活的最近三次 Session Archive

- Wizard 4.22.0 新增未注册 `internal-runtime/session-store/`：每次激活在调用时工作目录创建同一
  `session_id` 的 `codex_context/wizard-sessions` 与 `codex_artifact/wizard-sessions` pair，保存 bounded
  operational context、产物 manifest 与 checkpoint/final 状态，并按 `created_at+session_id` 只保留
  marker 完整的最新三组。跨进程锁、原子控制文件、跨文件摘要对账、prune intent、路径/链接拒绝和
  secret/大小边界共同 fail closed；未知、损坏、旧布局及 Managed canonical state 不猜测删除。
- 通用 archive 与 Managed Workflow 的 Task Context、CAS、lease、resume、provenance 和完成权限保持
  分离；Direct Execution 仍不加载内部 Module、不分配 task id，也不因 archive 自动触发 Managed
  admission。Route metadata、capability schema/registry、版本和相关 Module 边界已同步。
- Windows SafeNet 保护的 Wizard 自测新增人工维护 `.source`，并连同 Session Store 纳入固定同步器；
  该同步器当前拥有十项不可由调用方扩展的投影。
- 上下文治理以 `wizard-session-store-v1` 显式接纳这次常驻入口成本；Wizard 与 Workflow Runtime 相对
  新基线的 active-total 增量均为 0，`context_governance=PASS`，旧 milestone 继续保留历史差值。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md` 与 `BUSINESS_FUNCTION_MAP.md`。定向 Session Store、
  Route、routing consistency、固定投影、强模型合同、cluster audit 与 Windows Wizard self-test 均 PASS；
  六项正式发布前置命令均 PASS；Windows Full 为 112/113 PASS，唯一失败是本次 Diff 未触达的
  `runtime-execution-selftest` 既有破坏性命令策略边界，因此最终 Gate 如实为 `partial`。未创建 commit 或分支。

## 2026-08-27 — Direct Git 授权、macOS standalone 与 tracked Python 修复

- Wizard 4.21.0 将显式 commit/push 请求绑定到当前 user message：中文连续表达与英文动作均可精确识别，
  caller boolean/task intent、引用文本、只读讨论和否定语句不能伪造通过；Router 不自签权限，Host 以同进程
  `AuthorizationContext` 交给 canonical Policy allow 后直达原生 Git，不为发布
  新增 Verification、Scope finalization、review/test 或 `safe_commit.py` 生命周期。force push、PR 与未授权
  新分支禁令保持不变；capability 同步表达其按需网络、commit 与 push 能力。
- tracked-Python adapter 改为仅在工作树字节确认受保护/NUL/不可读时读取实时 Git index；普通语法错误
  不再被旧投影掩盖，受保护 `py_compile` 真实产生目标 bytecode。Python argv 解析覆盖 `py -3`、常见
  interpreter flags、`-X`、`-c/-m`，防止把选项误当脚本路径。
- Task Context 与 Code Map standalone 自测解析 macOS `/var`→`/private/var` alias，但不放宽产品 symlink
  边界；全局忽略 `.DS_Store`。三个 Map consumer 的单 Skill copy 在覆盖目标前验证同安装根 Wizard Graph IR，
  根级 Registry copy 继续闭合依赖，缺 owner 时明确失败关闭；目标替换使用同根 lock/staging/backup 事务，
  promotion 失败恢复旧安装，遗留事务状态失败关闭；installed Code Map selftest 不依赖源码仓库 harness。
- 更新三张工程地图与本记录；验证结果以本轮最终报告为准。commit 尚未创建（用户本轮未要求）。

## 2026-08-27 — macOS Full 平台覆盖与受保护投影闭环

- macOS Full 不再执行 Windows-only install-scope 检查；Workflow Runtime 与 Decision Graph 只接受
  精确绑定到 test id、runner 和原因的异平台 optional skip。`validate-skills` 将缺少非原生
  PowerShell runner 结构化为 `required_checks_complete=true`、`coverage_complete=false`，保留覆盖
  缺口但不再把当前平台 112/112 个必需检查的 PASS 降级为 PARTIAL。
- Diagram 自测兼容 macOS `/var` 到 `/private/var` 的解析结果和系统 Bash 3.2 的 nounset 空数组；
  routing symlink 清理、Execution Adapter destructive fixture 与 Python compile integrity 均改用
  POSIX-safe 行为。显式 `py_compile` 输出固定进入仓库外临时目录，临时根解析回仓库内时失败关闭，
  Full 前后仓库内 `.pyc` 指纹保持不变。
- 受保护 healthcheck 投影继续由人工维护 `.source` literal 和固定物化器拥有。POSIX 原子替换在安装
  staged inode 前继承目标 mode；current-install parity 使用平台中立 raw specs，而不是当前 Host 已过滤
  的执行列表。source digest、sidecar 和固定镜像已按既有十路径同步合同更新并通过一致性回归。
- 更新 `CODE_LOGIC_MAP.md` 与本记录。组件拓扑、公开 Skill、Registry 形态和用户可见业务能力未变，
  因此不更新 `CODE_STRUCTURE_MAP.md` 或 `BUSINESS_FUNCTION_MAP.md`。

## 2026-08-27 — 显式 Git 发布改为直接执行

- 用户当前指令明确要求 commit、push 或 commit 后 push 时，Wizard 直接使用原生 Git，不在发布动作中
  启动或重跑 Verification、Scope finalization、review、test、lint、typecheck、build、format 或 codegen，
  也不调用 `safe_commit.py`。Verification 仍负责工程实现的完成判定，但不再作为显式发布指令的前置步骤。
- 动作级授权仍不扩张到新分支、force push、PR、凭据处理或其他外部动作；Git 失败时如实报告，不用
  额外检查替代用户要求。同步更新 Wizard、工具说明与 `CODE_LOGIC_MAP.md`。
- `.business-map/`、`.code-map/` 与 `business-knowledge/` 的实例内部同时包含 canonical fact/input
  layer 与可重建 projection，不能把其中每个文件都归类为 generated。`7a6a707` 带入的三个完整实例
  是 2026-08-21 工具运行形成的 project-local snapshot：在 `b648305` 及更早历史中未跟踪，也不是
  skill 安装或运行依赖。普通 follow-up commit 将其全部移出 tracking，按 runtime-local 根边界忽略并
  保留本地数据；可复用源码仍只在 `wuyong-code-map/`、`wuyong-business-map/` 与
  `wuyong-business-knowledge/`。更新 `CODE_LOGIC_MAP.md`；组件拓扑和用户可见业务能力未变，因此不
  更新 `CODE_STRUCTURE_MAP.md` 或 `BUSINESS_FUNCTION_MAP.md`。

## 2026-08-26 — Architecture 平台无关验证入口收口

- `wuyong-architecture` 的 capability 机器命令不再依赖 Bash，直接调用统一 Python 验证实现；
  `skill_capability_lib.py.source` 继续作为命令生成事实源，`skill.capability.json` 仅由既有同步流程更新。
- 统一入口检测当前平台并选择兼容的 Python 3 启动器；Windows 优先使用 `py -3` 读取 SafeNet
  保护文件，Linux/macOS 继续复用当前 Python。三个平台共享同一入口和 required 语义，各自 shell
  或 PowerShell 脚本只保留为调试适配入口。
- 结构测试覆盖 Windows/Linux/macOS 的入口、命令、平台适用性和 required 语义；没有原生 Host 的
  Linux/macOS 仍明确为 `not_executed`，不冒充实跑通过。公开 Skill 和内部 Module 数量均未变化。

## 2026-08-25 — 关键执行链收口与可信完成语义

- 以 `d33842391ec30973633abeb5bb45b8d40a394f1a` 为当前工作树基线复核历史问题；Wizard 4.20.1
  将高风险 route 明确为 `needs_policy_decision`，Policy Enforcer 0.12 给出正式三态决策后，
  Execution Adapter 0.2 才能依据与 task/request/target 绑定的同进程可信对象授予执行权限。
- Verification Gate 1.3 将 mandatory independent review evidence 绑定 implementer/reviewer identity、
  task/session、当前本地最终 diff、实时 Scope、结果摘要和时间；缓存 Scope 行只作诊断，调用者自填普通
  对象、空 diff、跨任务重用或 review 后的新修改均不能通过。公开 factory、自填 implementer/reviewer
  与 caller resolver 的组合已从错误 PASS 修正为 inconclusive；同进程回执仅作诊断且不冒充 Host 身份认证。
  Review Bundle 的 fixed-diff 文件集合改由经校验的 `diff --git` 文件段生成：rename 计 source+target，copy
  仅计 target，mode-only/binary 生成文件级 evidence，mode+text 与 rename+text+mode 同时保留文本 hunk
  和 metadata；非法或不一致 header 失败关闭，且不放宽与 live Scope changed files 的严格集合对账。
  相关 Verification 定向回归为 80 个 contract cases 与 1 个 deployed-copy case，均通过。
  但 requirement provenance 与 reviewer identity provenance 是两层：当前 caller bool/Route JSON 既不能
  证明真实 Host 任务指令要求 mandatory review，也不能用 `false` 或省略证明未要求；仓库同时缺少绑定
  instruction 摘要、requirement/policy、repository、task、Scope 且由 Verification 消费的 Host attestation
  和原生身份凭据，所以 mandatory 链仍为 partial/unverified，不能写成已完全闭合。
  Runtime Foundation 1.4 同步强化 Direct Scope 生命周期，并新增只读 Session 分类诊断。
- 健康检查由单一 canonical `CheckSpec` 集合派生平台命令，分别表达执行结果、required/optional skip、
  warning 与平台覆盖；子进程即使退出码为 0 且报告 PASS，只要结构化 required coverage 不完整，仍会
  汇总为 `unverified`，`skipped_checks` 与 warnings 也会完整传播。权威 `.source` 的定向测试通过；
  Windows SafeNet 增加十个固定投影的专用物化器：v3 sidecar 完整比较必需检查、平台集合、警告策略和
  三平台命令；维护写入与正式执行共用仓库身份锁，写前保存仓库外恢复记录，正式执行还会拒绝待恢复事务或投影漂移。
  后续加固将锁和事务固定到不受 `TEMP/TMP/TMPDIR` 影响的当前用户运行目录；既有事务不再自动信任，只有当前进程
  内存中采集的原始目标字节可用于受控失败回滚，当前环境旧版临时目录中的同仓库事务也会被识别并阻断。
  生效启动器与独立聚合检查均在完整执行期间持有共享锁。
- Workflow Runtime 3.7.1 只在 canonical Wizard workflow decision 与同进程 Policy `AuthorizationContext`
  完成一次性可信注册后准入 Managed 执行；完整 binding 覆盖 admission/Policy、范围、执行、验证、完成条件、
  证据和预算，普通 JSON/CLI 只能分类，不能取得执行权限。默认宿主预算仅在该路径由 runtime 自采真实 UTC
  后物化，恢复复用已签名状态中的原 envelope，耗尽转为 `replan_required`；普通 Direct 不创建预算或持久化
  状态。当前没有真实 Host adapter 将用户显式预算绑定为 `user_explicit/hard_stop`，该 schema 分支尚不可达。
- Full 的 Workflow Runtime 检查改由 source-owned 根入口动态加载受保护聚合器的唯一清单。只有路径受限且
  Git HEAD 已登记的同名 `.source` 才会替换执行候选；三组旧正向 fixture 则由同时绑定解码摘要、类/方法集与
  用例数量的兼容适配器精确升级为当前可信准入夹具。适配器不替换产品验证，原聚合器仍决定顺序、必需项和退出码；
  Orchestrator 16 项、Bridge 13 项与 Host Runner 4 项全部通过，只有 1 项异平台可执行路径用例作为可选未执行项结构化报告。
- Wizard 入口文案压缩后，当前 active-total 增量为 249 字节，低于 accepted baseline 的 369 字节阈值；
  capability Registry 当前 `context_governance=PASS`，不再保留此前 736 字节超限状态。
- Wizard 协作策略改为按独立调查、验证、强制复核、无写冲突 work unit 或用户明确要求触发；trivial
  任务不再为了形式强制 helper。Architecture 0.2.0 增加统一 Python 验证实现和各平台适配入口；Business Knowledge 1.3.1
  从同一模型生成默认 Reader 与 Reviewer/Agent 双视图；渲染 API 把 `process_success` 与
  `knowledge_status` 分开，并按非零覆盖、明确时效、全部缺口和未解决冲突保守计算知识完整度。
  Business Map 1.4.2 在 Windows 自测中只对一个固定的 SafeNet 临时 `.py` 重命名失败夹具使用复制后删除的窄适配；
  完整 acceptance matrix 仍实际执行，不影响产品路径。
- capability 1.2 的生成投影分别读取 `invocation.user_entry`、`invocation.model_discoverable`、
  `invocation.internal_only` 与 `routing.direct_activation.allowed`，不再用兼容 `skill.discoverable` 或派生
  classification 覆盖正式调用语义；`invocation.user_entry=true` 的必需集合直接复用
  `DIRECT_ACTIVATION_ALLOWED`，Architecture 与 Workflow Runtime 误标为 false 会被 capability 校验阻断；
  受保护的 legacy skill-set consumer 尚未同步。
- Verification Runtime 只允许固定 capability Registry `.source` adapter 的显式只读检查参数；
  默认写模式、隐藏 root、旧受保护 builder、其他 `.source`、`-V/-O/-OO` 和未知组合全部在执行前拒绝。
  这组规则通过现有 capability source 自测执行专用参数矩阵，未新增 CheckSpec 或改变计划数量。
- 有写入的完成语义改为 Verification 预关闭回执与 Scope 原子关闭记录两阶段收口。
  预关闭回执绑定完整验证结果、验收矩阵、Session/合同/Task Kernel/仓库与最终修改摘要；
  Scope 在持有写入协调锁时再次计算真实 Git 摘要，然后把 `closed` 状态与
  `verified_completion_record` 原子写入。关闭后索引清理或重载异常会显式警告，但不再将已持久化的完成状态
  误报为未知；关闭前修改摘要漂移、伪造或复制回执、跨 Session 重放依然保守失败。
- 管理性关闭新增结构化结果入口，继续保持 `verified_completion_record={}` 与
  `task_completion_claimed=false`。损坏的同仓库 Session 导致派生索引清理失败时，调用方收到规范关闭投影和
  结构化警告；兼容入口仍返回原 Session 映射并发出警告，不改写或删除损坏证据及其他有效 Session。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md` 和本记录；公开 Skill
  仍为 7 个、注册内部 Module 仍为 8 个，没有新增第二套公开入口。Code Map 临时上下文的 canonical
  source CLI 现通过摘要绑定 adapter 仅在 Code Map 候选排序中累计 touched file、symbol/module、route、
  intent、acceptance 与 dependency 等独立信号，Business Map/Business Knowledge 排序保持原样，同时
  保留诚实零命中、陈旧、部分覆盖和截断语义。SafeNet 专用的 Wizard routing runtime 同步入口现在
  固定物化根级/安装包 Route 副本、安装包 Module loader、Verification Runtime、Verification Gate Core、并发激活回归、
  Archify 配套副本安装器与对应 Windows 安装回归，共八个固定映射；Windows 根包装器、平台安装器与 Wizard 安装器在任何安装写入前只做
  一致性检查。同步后的受保护 Route 对高风险操作保持 Policy 待决与默认零写权限，loader 对未知 route
  失败关闭；健康检查使用独立的六投影同步入口。Business Knowledge 新增公开 canonical `.source` CLI
  adapter；它复用受保护执行实现与渲染器的单一事实模型汇总函数，在所有动作上统一分离进程成功、
  知识完整度、覆盖、时效、缺口和冲突，普通业务缺口仍保持成功退出。受保护旧 CLI 本身未被改写。
- Archify 的 Windows 配套副本安装改为对 `WinError 5/32/33` 执行短时有界重试，并在每次重试前
  重新确认源目录身份和目标缺失。目录发布、旧版备份与恢复同时绑定目录身份和清单字节；只读受管树
  可安全清理，符号链接清理不会跟随修改目标。恢复目标被新对象占用时不覆盖该对象，保留唯一备份并
  明确报告恢复未完成。对应正式 Windows 安装回归已经纳入同一个八项固定映射。
- Capability 同步与校验改由固定 `.source` adapter 先加载 `skill_capability_lib.py.source`，再复用
  既有 CLI；Verification Runtime 只接受三个 adapter 的精确只读参数，并明确拒绝旧受保护 CLI。
  Runtime 的 canonical 源码与运行投影由上述八项固定映射保持一致。
- 实际验证命令与退出码见本任务最终报告；未创建分支、commit、push 或 PR。

## 2026-08-22 — Code Review Graph adoption 与 Agent Map Context

- 以固定上游 revision `2c6dae32643572ee528eb9b77dbcc17f58f3a8c9` 评审
  `tirth8205/code-review-graph`，只吸收有界图查询、诚实空结果、增量依赖闭包和 provider-neutral
  intake 思路；不复制/安装上游源码，不引入 Graph DB、embedding、GraphRAG 或新公开 Skill。
- Code Map 1.7.0 在共享 Graph IR 上为 node/edge/evidence/token 分别设界，输出稳定
  shown/total/truncation reason 与 Honest Zero；增量更新支持同 hash no-op、反向依赖闭包和显式
  incident-edge 删除回执；partial 依赖覆盖保持 `dependency_edge_coverage_partial`，外部 provider
  后续 revision 基于精确 base graph 生成可应用的 candidate/unverified delta。
- Wizard 4.19.0 新增未注册、stdout-only 的 Agent Map Context runtime；按当前 task/assignment 从
  已有 Code Map、Business Map `CONTEXT.md`、Business Knowledge Review Pack 裁剪低 token 上下文，
  不创建 Task Context/artifact、Map，不触发刷新或联网研究。
- 三张工程地图同步 runtime 拓扑、Direct 调用流与用户可见的上下文能力；三类 Map authority、
  Managed Workflow、Verification Gate、7 个公开 Skill 与 8 个内部 Module 的边界保持不变。
- macOS Skill self-test wrapper 在进入严格路径边界测试前把系统临时目录规范化为 real path，避免
  `/var` 到 `/private/var` 的系统符号链接被测试 fixture 误认成不安全的间接路径。
- 验证命令与结果见本任务最终报告；未创建 commit、分支或 PR。

## 2026-08-22 — Architecture Intelligence cluster

- 新增一个根级公开/可安装 `wuyong-architecture`，内含 8 个仅按需加载的 operation reference；没有创建第二套 Wizard 生命周期或内部 Module。
- 新增统一 `architecture-map.md` 模板、schema、引用闭包校验器、自测，以及绑定真实 revision 的 mouse-finance / mouse-terminal 静态示例。
- 公开 Registry 从 6 增至 7；新能力遵循既有根级 `wuyong-*` 目录与安装合同，没有引入第二套公开 Skill 布局。
- Wizard 4.18.0 增加 architecture 直接激活与精确领域意图路由；Architecture 不替代 Business Map、Code Map、Workflow Runtime 或 Verification Gate。
- 三张工程地图同步新拓扑、调用流和用户能力；实现与发布保留在既有 `main`，不创建新分支或 PR，不使用 force push。

## 2026-08-21 — Archify 固定快照与 Wizard 配套安装

- 在外部 Archify 旧集成退役之后，以一套边界更小的新方式引入 Archify 2.15.0：仓库新增由完整
  文件清单校验的 `3rd-project/archify` 固定快照并保留 MIT 许可证；上游 `SKILL.md` 不进入
  Mouse Skill 路由，快照也不计入公开 Skill 数量。
- Wizard 在用户或 Codex 主目录安装范围（`user` / `codex-home` scope）将快照安装到实际 Skill
  根目录的 `.wuyong-third-party/archify`；仓库安装范围（`repo` scope）不写配套副本，显式可执行
  文件或根目录配置继续优先。
- 未提供显式配置时，运行位置解析器先要求每个内置候选的目录与清单成对存在；只出现一项表示
  安装不完整并立即阻断。完整候选按顺序校验并选用首个有效项；没有候选通过且发现内容、上游
  身份或版本不兼容时阻断。两个候选都完全不存在时才继续解析 `PATH`，所有来源均不可用时阻断。
- 新图默认通过 `run_bundled_archify.py` 验证并调用 Archify 绘制与交付；内部
  `bundled_archify_entrypoint.py` 只提供运行位置解析函数。DiagramSpec（图形规格）校验、按稳定 ID 修改和旧
  本地渲染器文件仅保留为内部检查或明确兼容工具，不能在 Archify 已经开始执行后接管失败。
- 当前版本为 Wizard 4.17.0 与 Diagram Designer 0.6。本轮不恢复已经退役的旧外部提供方登记、
  启动桥接、门面或适配器合同及 Wave D 交付材料。公开 Skill 仍为 6 个，内部 Module 仍为 8 个；
  三张工程地图同步当前事实。下方 4.16.0 / 0.5 条目保留当时的退役历史。

## 2026-08-21 — 退役外部 Archify Diagram 集成

- 删除外部提供方登记与审查文件、adapter/facade/activation bridge、类型化中间表示（Typed IR）
  请求结果合同、端到端（E2E）/Agent smoke、交付材料与 review bundle；仓库不再通过旧路径发现、
  探测、配置或调用该外部引擎。
- 保留接入前已有的 `wuyong-diagram-designer`，恢复为仓内 DiagramSpec validate/render/patch 与
  确定性 SVG/HTML 能力；Diagram Module 升至 0.5，Wizard 升至 4.16.0。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md` 与本 CHANGELOG；
  历史条目继续记录当时事实，但不参与当前路由、注册或执行。

## 2026-08-20 — Wave D3 Diagram 生产交付与 Task Context checkpoint 修复

- Wizard 升至 4.15.0、Diagram Capability 升至 0.4、Runtime Foundation 升至 1.3、Task Context
  升至 0.22；独立 Archify 2.16.0 的公开合同新增 headless `export`，`deliver` 的 HTML 与同 stem
  JSON receipt 成为事务交付对，SVG/PNG 不再依赖 viewer interactive export。
- Diagram adapter/runner 对 receipt 使用 bounded strict JSON，验证 stdout/sidecar 精确 bytes、
  source/output path/bytes/SHA-256、semantic fingerprint 与阶段间文件 identity；超限/timeout 清理
  完整 task-owned process tree，交付后的替换和 TOCTOU 漂移 fail closed。
- Wave D3 对 architecture、workflow、sequence、dataflow、lifecycle 与 stable-ID patch 路径执行
  public deliver/export/visual-check，每个 case 的十项自动检查均通过；自动结果仍保持
  `visual_review_status=pending`、human review 未执行和 `task_verification=not_evaluated`，不取得
  人类视觉审查或 mouse-skill task PASS 权限。
- Task Context checkpoint 将旧 current snapshot 明确作为 historical revision/digest CAS base，
  将新候选绑定 Workflow 推进后的 current canonical state；旧 state hash 不再错误阻断合法推进，
  错误 current state 或 CAS 仍在原子替换前失败并保留旧快照。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md`、本 CHANGELOG 与
  `tools.md` 的真实 Agent smoke 入口；源码、registry/capability 和完整验证结果见本轮提交与最终报告。

## 2026-08-20 — Wave D2 Diagram 公共激活与完整 Archify 验收

- 补齐 `$wuyong-task-wizard` 的真实 diagram 激活闭环：安装包内确定性 route engine 只在明确绘图意图时产生 `optional_modules`，activation bridge 从 internal registry 解析 `wuyong-diagram-designer` facade；用户无需知道内部 Module，普通或否定绘图请求保持零 Archify probe。
- 将 opt-in 真实 Archify runner 扩展为五类 deliver + visual-check、architecture compare 与 stable-ID patch 后 validate/deliver/visual-check；fake/unit 测试与真实外部引擎证据继续严格区分。
- 视觉 evidence 只记录自动 containment/capture 与 model review，稳定摘要写入 `docs/architecture/archify-diagram-visual-acceptance.md`，`visualReview` 保持 `pending`；Archify engine PASS 仍不拥有 task PASS 权限。
- Wizard 升至 4.14.0，Diagram Capability 升至 0.3；同步 capability、registry、context pointer、source/mirror/projection、地图与验证合同。真实命令和前后 protected baseline 见本轮最终报告。

## 2026-08-20 — Healthcheck Canonical Entry 与单项超时闭环

- 收口两条正式命令：Linux、macOS 与普通 POSIX 直接执行人工维护的
  `run_all_checks.py.source`，Windows SafeNet 继续执行 `run_all_checks_protected.py`；内部受保护
  `run_all_checks.py` 镜像不再被文档声明为独立用户入口，也没有被直接改写或物化。
- Decision Graph 检查改用 600 秒单项超时；全局 300 秒默认值、并发属性和 CPU 资源分类不变。
  Windows wrapper 不再注入全局 600 秒参数；计划摘要继续覆盖完整 `CheckSpec`，因此命令、超时、
  并发或资源分类漂移都会在执行前失败。
- CI 按平台执行对应正式入口，并在三平台运行入口合同与受保护计划一致性短测；没有新增第二套
  检查列表、调度器、状态分类器或摘要实现。
- 根行为测试按宿主选择正式入口；`audit_skill_cluster --include-all-checks` 复用既有生效计划加载器，
  不再绕过唯一 Decision Graph 补项。固定入口验证覆盖当前文档、CI、测试清单与这两条内部调用。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md` 与本 CHANGELOG；Decision Graph 业务逻辑、
  公开 Skill、注册内部 Module、capability、Registry 和业务功能地图均不变。

## 2026-08-20 — Diagram Capability 接入独立 Archify Engine

- `wuyong-diagram-designer` 从自有 renderer/validator 定位收敛为 diagram intent 命中后才加载的内部 Capability / Facade / Adapter；公开 Skill 与注册内部 Module 数量不变，普通非 diagram route 不探测或加载 Archify。
- 高质量 diagram 的 Typed IR、schema、validation、layout/routing、rendering、viewer、visual-check、export 与 architecture delta 明确由独立 MIT 项目 Archify 拥有；mouse-skill 不 vendor、复制或 import Archify internals，只调用其公开 CLI。
- Adapter 边界投影为 resolve/probe、argv invocation、receipt/diagnostics/artifact identity normalization 与 fail-closed 分类；legacy `DiagramSpec`/renderer 只保留显式 compatibility fallback，且不得在 Archify invocation 已失败后掩盖失败。
- Archify engine evidence 与 mouse-skill task verification 分层：Direct 只在本任务内临时消费 receipt/digest，admitted Managed 才通过既有 Artifact Provenance 与 Workflow links 持久化；只有 Verification Gate 拥有 task PASS 权限。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md` 与本 CHANGELOG；字段级合同仍以 capability/schema/源码为准，地图没有复制 Archify receipt 或 IR schema。验证见本任务最终报告，未创建 commit。

## 2026-08-19 — SafeNet Protected Healthcheck Plan Closure

- 确认仓库内不存在 `run_all_checks.py.source` 到 SafeNet 受保护镜像的合法物化器；`.source` 继续是
  人工维护的编排事实源，受保护 `.py` 继续是执行镜像，没有新增写入式复制器、同步器或物化命令。
- Windows 受保护命令行（protected CLI）改为固定的生效计划启动器（effective bootstrap）：继续复用受保护 `run_all_checks.py` 的唯一
  执行、并发、状态、退出码和摘要实现，仅在镜像缺项时补入规范固定的
  `decision-graph-selftest`，不维护第二份完整检查列表。
- 每次启动在运行任何检查前以 sidecar 内固定的规范化换行后的 UTF-8 整文件 SHA-256 绑定权威源码
  并在读取前后复核，
  同时以抽象语法树（AST）只读解析源码内唯一的静态投影 literal；受保护基础计划和生效计划摘要
  只从该 source-owned literal 取得并校验。不导入或执行 `.source`，未授权的节点、顺序或
  `CheckSpec` 漂移直接失败即阻断（fail closed）。
  未来镜像包含规范完全一致的 Decision Graph 检查时，兼容补充自动不执行（no-op）。
- 更新 `scripts/README.md`、`CODE_STRUCTURE_MAP.md` 与 `CODE_LOGIC_MAP.md`；公开 Skill、注册内部
  Module、capability、Registry 和业务功能地图均不变。验证见本任务最终报告。

## 2026-08-19 — Managed Decision / Execution Graph

- 新增未注册的 `internal-runtime/decision-graph` task-domain adapter，复用统一 Graph IR 的稳定标识、排序与图结构；没有新增公开 Skill、Module、route、数据库或普通启动上下文。
- Decision 成为不可变一等记录，只允许公开理由摘要、真实 basis references 与结构化 outcome；递归拒绝任何思维过程或模型置信度字段。
- 固定 8 类引用节点与 13 类关系，新增端点矩阵、悬空/重复/摘要/时间/路径校验、组合因果环与 `SUPERSEDES` 环检测，并提供正反 trace、结构化 precedent、direct/transitive impact 和 point-in-time 基础。
- admitted Managed Workflow 通过既有 lease、workflow revision CAS、artifact links 与 Task Context 跨平台安全 I/O 持久化；Decision records 拒绝删减/回滚，`graph-index.json` 是并发摘要复核、可删除重建的非权威投影。Direct Execution 仍为零持久化。
- 新增 Wizard/host post-commit managed adapter：仅在实质工程 Decision 时激活，派生 workflow/run 作用域的 Task/WorkUnit 引用，并在 Artifact Provenance 或 Verification Gate 提交后增量同步；Runtime 不在状态锁内回调 Graph，无实质 Decision 时不创建图文件。
- Managed 验证先从 canonical WorkUnit result 与 Artifact Provenance manifest 派生 Gate 验证执行对象，再以 Gate 自有的上下文与单项验收收据建立关系；单项验收状态与整体完成状态分开保留，底层 `register-node` / `link` 不能写入 Managed 存储。
- Verification Gate 1.2 与 Runtime Foundation 1.2 新增可重放的不可变结果收据；收据安全写入当前 workflow 的 runtime artifact 目录并通过既有 `artifact_links` 绑定，进程恢复后的显式图同步可发现收据并补齐尚未提交的验证关系，不增加第二套状态机。
- 新增按需 `decision-trace.md` context reference；只在 admitted Managed + material Decision，或明确读取既有 precedent/impact/trace 时加载，不加入 startup context、不注册新 Skill/Module。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md`；公开 Skill 与注册内部 Module 数量不变。验证见本任务最终报告，未创建 commit。

## 2026-08-17 — Wizard Mandatory Multi-Agent + Task-Tree Ceiling

- Wizard 方案讨论新增 evidence-over-agreement 合同：用户判断需要先验证，不是默认事实；Agent 必须报告反例、代价和更优方案，禁止谄媚、迎合式同意与无依据赞美，同时不得为反对而反对或改写用户目标。
- 每次 Wizard 激活都必须请求至少一个安全 helper；trivial 与纯串行实现使用最小只读 helper，Host unavailable 时显式降级，unknown 时必须轻量尝试。
- Direct route/activation 从 Host-observed live task-tree count 扣减 spawn slots；Main 计入，整个 task tree 同时最多 5 个 agents，Direct、Managed、verification 与 nested spawn 合计最多 4 个 helpers/workers。
- Managed Workflow 在 CAS 锁内限制 assignment reservations，`ready|dispatched|reattached|partial|unknown_outcome|stale` 均占 slot，终态/cleaned 后才补位；Host packet 固定投影 5/1/4 上限并要求 spawn 前再次原子检查。
- 更新 `CODE_STRUCTURE_MAP.md`、`CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md`；Wizard 升至 4.13.0，Workflow Runtime 升至 3.6.0。验证见本任务最终报告。

## 2026-08-13 — Wizard Multi-Agent Consistency + Final System Time

- blocking readonly opportunity、spawn request、Host observation 与 consumer-edge wait 分层：只有 capacity 内 requested 且已观察到的 helper 才是 wait target，Host unavailable 或 spawn failure 不制造永久依赖。
- resource conflict 的 canonical authority 改为精确 `resource_conflict_writer_ids`；只冻结命中 writer，unknown、readonly 和 duplicate ID fail closed，其他 writer/helper 继续。
- Wizard Final Reporting 在全部最终动作完成后采样 Host-local clock，并以带 UTC offset 的系统时间作为所有任务状态的最后一行；不新增 Runtime、Scheduler 或持久状态。
- 更新 `CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md`；Wizard minor 版本升至 4.12.0，验证见本任务最终报告，未创建 commit。

## 2026-08-13 — Wizard Early Fan-out Hardening

- Direct Execution 在 initial scope 后、deep exploration 前显式执行 early fan-out checkpoint；blocking readonly helper 也立即 spawn，只在真实 consumer edge 等待，并允许新 surface 与 verification 阶段再次 fan-out。
- Temporary opportunity contract 删除未执行的 `depends_on` 与无行为收益的 `estimated_weight`；Host 容量有限时 blocking helper 优先，resource conflict 只冻结相关 writer，readonly helper 继续。
- Route、capability、conditional context pointer 与行为测试同步该合同；不新增 scheduler、DAG、Runtime 或持久状态，Knowledge Accumulation lifecycle 未变。
- 更新 `CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md`；Wizard patch 版本升至 4.11.1，验证见本任务最终报告，未创建 commit。

## 2026-08-13 — Wizard Opportunistic Temporary Delegation

- Direct Execution 从“至少两个 ready work”改为：非 trivial 且发现至少一个有价值的 safe-overlap 辅助机会时尽早启动 temporary helper；readonly 默认 non-blocking。
- 写 worker 仍要求 concrete disjoint scope；冲突只串行相关 writer，Host unavailable 回退单 Agent，Host unknown 可轻量尝试，任意 temporary helper 数量均不触发 Managed Workflow。
- 复用既有纯 activation contract 与 Host delegation，不新增 Skill、Module、scheduler、DB 或持久 runtime；Knowledge Accumulation lifecycle 未变。
- 更新 `CODE_LOGIC_MAP.md`、`BUSINESS_FUNCTION_MAP.md`；Wizard minor 版本升至 4.11.0，验证见本任务最终报告，未创建 commit。

## 2026-08-13 — Development Knowledge Accumulation Reliability Finalization

- Code Map development merge 按 canonical evidence/node/edge ID 唯一合并，并在写前拒绝 duplicate、无效 delete/rename provenance 与 invalid merged graph。
- Scope 仅在 task-local ownership candidate 同时获得 canonical manifest/transaction/projection proof 和当前 digest 时接纳 Map artifact；unknown generator、tamper 与非 canonical Map 文件保持 unrelated，no-touch/readonly 优先。
- Business Map explicit BUILD completion 延后到 PROMOTE、PROJECT、VALIDATE 执行成功后，并由既有 KB writer lock + atomic write 串行持久化；AZ 以真实 readonly、no-touch 和 active-write conflict 场景证明边界。
- 更新 `CODE_LOGIC_MAP.md` 与 `BUSINESS_FUNCTION_MAP.md`；公开 Skill 与内部 Module 数量、三类 knowledge authority 和 automatic incremental/full BUILD 边界均未改变。验证见本任务最终报告；未创建 commit。

## 2026-08-13 — Wizard Development Knowledge Accumulation

- 普通 development write task 在 code freeze 后自动执行 touched-scope Code Map 增量同步，并从任务 evidence
  评估 material Candidate，经现有 Business Map PROMOTE admission；显式 BUILD 保留，自动路径不做 full scan/full
  BUILD，也不默认触发外部 Business Knowledge research。
- 缺失 Map 只允许 partial/incremental seed/bootstrap；static code 不升级为 business truth，worker 不并发写 Map，
  no-material 是正常 no-op，Map failure 对最终状态可见。更新 `CODE_LOGIC_MAP.md`；没有新增 public Skill、Internal
  Module、Workflow Runtime dependency、数据库或第二知识库。
- verification: canonical full suite PASS（108 PASS、4 SKIP、0 failure）；context governance、Scope Audit、trigger/
  routing、Map lifecycle/acceptance 与 capability registry PASS。

提交引用可写最终 commit SHA、tag，或对尚未创建 commit 的同批变更写
`本次地图 bootstrap 提交（见 Git history）`，避免文档产生自引用 SHA 循环。

## 变更

### 2026-08-12 — Business Map Knowledge Lifecycle Finalization

- change_scope:
  - Business Map 1.2 将 Candidate Pack v2 定为新 admission 严格合同；v1 保持历史可读，未 committed v1 仅在 target、namespace 与 action 可唯一推导时显式 normalize，原始 Candidate 不改写。Business Knowledge 1.2.3 bridge 输出 v2。
  - `committed` transaction 成为不可重新 publish 的 terminal state；历史 replay 只验证 Candidate/Transaction/Decision metadata 并返回历史 Decision，不依赖 staging，也不要求当前 canonical 等于历史 before/after digest。
  - `index/conflicts.md` 统一持有结论条目、实体、关系和验证中的未解决冲突；PROMOTE/MAINTAIN/PROJECT 由本地 KB-wide 独占 writer lock 串行化，不引入 Workflow Runtime、数据库或服务。
- map_impact:
  - 更新 CODE_STRUCTURE_MAP 与 CODE_LOGIC_MAP；用户可见 BUILD/MAINTAIN/PROMOTE/PROJECT 能力集合未扩展，因此 BUSINESS_FUNCTION_MAP 不变。
  - 公开 Skill 仍为 6，Registered Internal Module 仍为 8；canonical Knowledge authority 与 Business Knowledge 只读边界不变。
- validation:
  - 见本任务最终报告；未创建 commit。

### 2026-08-12 — Business Map Knowledge Lifecycle Hardening

- change_scope:
  - 版本事实同步为 Business Map 1.1、Business Knowledge 1.2.2；后者只增加 target-bound proposal bridge 适配，仍不取得 Business Map 写权限。
  - Business Map admission 在既有 Skill 内升级为 Candidate → prospective staging → full deterministic validation → lightweight transactional publish → Decision；`admission/transactions/` 持有 owned file digest/progress 与 crash retry/recovery，不引入 Workflow Runtime、数据库、公开 Skill 或 Internal Module。
  - MAINTAIN、PROMOTE 的资料更新与 supersession 共用 dependency invalidation；ontology predicate semantics 决定 single/multi/temporal conflict，Entity identity 使用 namespace/type/canonical_key，Candidate action 与 target KB binding 成为确定性 transition/admission 合同。
  - PROJECT 只从 committed snapshot 按 Knowledge Page、per-entity/scope Coverage、CONTEXT、manifest/check 排序；operation 分开报告 execution status 与 knowledge status，BUILD 结构成功但知识不完整时保持 partial。
  - 公开 Skill 仍为 6，Registered Internal Module 仍为 8；Business Knowledge 继续只读，proposal 继续通过 target-bound Candidate Pack 回流唯一 Business Map admission owner。
- map_impact:
  - 更新 CODE_STRUCTURE_MAP、CODE_LOGIC_MAP、BUSINESS_FUNCTION_MAP；canonical 业务事实、分类和关系图仍是事实层，transaction staging 与所有页面/index/CONTEXT 不是第二知识库。
- validation:
  - 见本任务最终报告；未创建 commit。

### 2026-08-12 — Business Map Knowledge Construction Lifecycle

- change_scope:
  - 修复冲突结论支撑 CONTEXT fact 的 admission 漏洞；CONTEXT definition 现在必须 reviewed、current、non-static 且不超过 160 字符。
  - Context Cost 拆分 catalog/activation/conditional/active-total，accepted regression baseline 与 8c/57d5b14 historical milestones 分离；Context Pointer 增加 registry owner 与 compact reachability gate。
  - Business Map 1.0 在既有 Skill 内增加 BUILD/MAINTAIN/PROMOTE/PROJECT facade、Knowledge Candidate Pack、唯一 admission、coverage/freshness、Knowledge Page manifest 和 Business Knowledge proposal bridge；公开 Skill 仍为 6、内部 Module 仍为 8。
- map_impact:
  - 更新 CODE_STRUCTURE_MAP、CODE_LOGIC_MAP、BUSINESS_FUNCTION_MAP；事实层仍由 registry、schema、资料条目、结论条目和关系图组成，页面与 CONTEXT 均为 projection。
- validation:
  - 见本任务最终报告；未创建 commit。

### 2026-08-12 — Context Cost / Invocation / Prompt Governance

- change_scope:
  - capability metadata 增加 user entry、model discovery、internal-only 三轴，以及 native overlap、deterministic value 和未测量 behavior delta；六个 public/installable Skill 与八个 INTERNAL_ONLY Module 数量不变。
  - Skill Maintenance 增加 Context Cost baseline/delta、Context Pointer、Vocabulary、environment-cache/no-op candidate 和 A/B observation governance；Wizard 将 Scope、Managed Workflow、temporary delegation 与复杂 Verification 分支移入条件 reference。
  - README/Cluster inventory 改由 Registry/capability 生成并检查 drift；环境成为低成本事实源，README 不再是仓库任务启动必读。
  - Business Map 增加绑定资料版本的轻量 `projections/CONTEXT.md` generate/check/stale 流，不建立第二知识库。
- map_impact:
  - `CODE_STRUCTURE_MAP.md` 增加 governance registry/script 与 Business Map projection 拓扑。
  - `CODE_LOGIC_MAP.md` 增加成本、invocation、pointer、no-op 与 projection stale 执行链。
  - `BUSINESS_FUNCTION_MAP.md` 增加 Agent Language Pack 用户能力。
- exclusions:
  - 未新增公开 Skill 或内部 Module；未 vendor upstream；未新增认知型 TDD/Debug/Review/Spec/Plan Skill；未改变 commit/push/publish 授权。
- verification:
  - 见本任务最终报告；未执行或失败的命令不会记录为 PASS。

### 2026-08-11 — Business Knowledge Research Quality & HTML Depth Patch

- change_scope:
  - `wuyong-business-knowledge` 升级为 1.1.0；Business Map 强依赖、只读边界、默认输出、事实层和统一 Graph IR 保持不变。
  - Business Map entity 增加 standalone/supporting/excluded research role，显式 conceptual identity 与关系支持 N:1 Topic consolidation；Domain taxonomy 优先复用 Business Map hierarchy，derived navigation 明确不是外部事实。
  - `next-research/update/run` 以 coverage、conflict、freshness、current-sensitive 与资料支持情况生成真实问题/查询 packet；Host 负责 Web，Python 负责材料接收、下一轮 gap 和 material-review diminishing-return stop rule。
  - 增加按结论组织的 Topic Synthesis、严格 SHA-256/excerpt integrity、ISO temporal validation、资料类别 freshness、N/A coverage 与 L4 Expert Depth 检查。
  - Topic HTML 从卡片集合提升为带 Overview、概念、领域模型、正常流程、设计理由、示例和常见误解的离线知识文章；Reading/Review 导航、真实关系 SVG、流程 SVG 与丰富搜索保持纯静态。
- map_impact:
  - `CODE_STRUCTURE_MAP.md` 同步 Skill 1.1.0 与 Topic/Synthesis/Article 结构角色。
  - `CODE_LOGIC_MAP.md` 投影 entity selection/consolidation、gap-driven multi-round Host contract、incremental update 与 L3/L4 gate。
  - `BUSINESS_FUNCTION_MAP.md` 投影用户可见的知识文章、authority-aware Review Pack、真实 taxonomy/关系图与增量研究行为。
- exclusions:
  - 未新增 Graph DB、embedding/vector database、GraphRAG、SaaS、Scheduler、Task Graph、Agent Runtime 或第二套 Business Map/资料/关系图 parser；未修改 Business Map、Code Map、Wizard、Workflow Runtime 或 Graph IR core。
- verification:
  - 见 `reports/business-knowledge-quality-depth/final-report.md`。

### 2026-08-11 — Business Knowledge Skill

- change_scope:
  - 新增 discoverable `wuyong-business-knowledge` 1.0.0；它强依赖并只读消费既有 Business Map，把外部领域知识与 Project Business Truth、Implementation Truth 分层。
  - 建立覆盖率驱动的外部资料研究、冲突/时态/freshness 检查和离线 HTML Knowledge Site，并支持由 JSON/JSONL/`wuyong-graph-ir/v1` 重建。
  - 路由支持显式 `$wuyong-business-knowledge`，自动触发仅覆盖研究业务背景知识、联网补充业务知识和从 Business Map 扩展行业知识等明确意图；普通工程任务保持零加载。
- map_impact:
  - `CODE_STRUCTURE_MAP.md` 增加第 6 个 discoverable Skill 及 Business Map→Business Knowledge 只读依赖。
  - `CODE_LOGIC_MAP.md` 增加 Business Map resolve/validate、真实 Web research、provenance、结构化事实层到 HTML/Review Pack 的派生流。
  - `BUSINESS_FUNCTION_MAP.md` 增加外部领域证据与业务正确性 Review 能力，并明确不复制 Map、不修改 Graph core。
- exclusions:
  - 未新增 Graph DB、embedding/vector database、GraphRAG、SaaS、Scheduler 或 Agent Runtime；未修改统一 Graph IR core；研究只输出 Business Map adoption proposal。
- verification:
  - 见 `reports/business-knowledge-skill/final-report.md`。

### 2026-08-10 — Real Parallel Execution Evidence & Spawn Decision Patch

- change_scope:
  - Host available 且原生 ready-now decision 存在两个以上有意义、安全重叠、无共享写/资源冲突的 work 时，Direct temporary delegation 从“优先考虑”强化为默认 spawn request；仅保留 trivial、真实依赖/冲突、Host 容量和明显委派开销反证。
  - 新增 task-local ephemeral decision/spawn evidence：ready-now decision、spawn requested、spawn observed、native verified activation 与确定性 fallback reason 分级可观测，不创建 task id/context/artifact。
  - caller contract interval 继续只证明 observation；只有既有 native Host evidence 可以验证 activation。duplicate discovery 可关联 assignment/runtime/spawn identity，overlap 只作为 concurrency metric，不冒充 A/B speedup。
- map_impact:
  - `CODE_LOGIC_MAP.md` 更新默认 spawn decision、ephemeral evidence funnel、native evidence 边界与 identity attribution。
  - `BUSINESS_FUNCTION_MAP.md` 更新用户可见的 spawn default、fallback 原因和真实 speedup 证据等级。
  - `CODE_STRUCTURE_MAP.md` 不更新：没有新增 scheduler、Agent runtime、Workflow state machine、Graph infrastructure 或 public Skill，组件拓扑不变。
- exclusions:
  - Route 的 adaptive/trivial/Host 三态架构、Managed Workflow、Scope、Verification、Code Map 与 Business Map 实现均未重构。
- verification:
  - 见 `reports/real-parallel-execution-evidence/final-report.md`。

### 2026-08-10 — Real-World Parallel Activation Patch

- change_scope:
  - 普通非 trivial 工程任务的 canonical delegation 默认改为 `adaptive-safe-overlap`；Route 的窄 trivial override 与显式关键词提示不再决定一般任务的并行资格。
  - parallel preference 与 Host `available|unavailable|unknown` capability 分开；Host 可用时允许 Direct temporary delegation，不可用时保留 adaptive policy 并回退单 Agent，未知时保持 host-dependent。
  - Scope Kernel 后的 `ready_now` 由强模型原生判断；没有新增 planner、scheduler、Agent runtime、固定角色或持久状态。
  - Direct activation contract 只做内存 telemetry、context sharding 与 observable repo/Graph/Git operation counters；synthetic speed 与真实 Host/Codex 证据明确分级。
  - Managed metadata 的 inflight 约束校正为每个 worker identity 一项；现有多 ready、无冲突 dispatch 行为保持不变。
- map_impact:
  - `CODE_LOGIC_MAP.md` 更新 adaptive route、Host 三态和内存 telemetry 执行流。
  - `BUSINESS_FUNCTION_MAP.md` 更新无关键词真实任务激活、trivial override 与 observable duplicate discovery 行为。
  - `CODE_STRUCTURE_MAP.md` 只同步 Wizard 4.6 / Workflow Runtime 3.4 版本与现有 support script；公开 Skill 数和拓扑不变。
- exclusions:
  - 未新增 public Skill、scheduler、Agent runtime、固定角色、Workflow state machine、Graph 能力、Scope 或 Verification 重构。
- verification:
  - 见 `reports/real-world-parallel-activation/final-report.md`。

### 2026-08-10 — Wizard Speed-First Parallelism Optimization

- change_scope:
  - Direct Execution 支持零持久化的宿主 temporary subagents；中型/跨模块 reconnaissance 默认按 safe overlap 并行，简单任务保持单 Agent。
  - 并行目标按 correctness、Scope containment、wall-clock、token/compute 排序；只串行真实依赖边、共享写路径和冲突外部资源。
  - progressive dependency unlock 取代无必要 wait-all；repo inventory/Graph 子图只查询一次并做 context sharding，worker 输出保持紧凑。
  - Managed Workflow 仅承载 persistence、跨会话恢复、正式长期 ownership、复杂 recovery 与持续写入协调；temporary delegation 不创建 task id/context/artifact。
  - synthetic benchmark 覆盖完全并行、渐进解锁、共享写冲突、Direct temporary delegation、host fallback、no-overkill 和 duplicate-scan 指标。
- map_impact:
  - `CODE_LOGIC_MAP.md` 更新 Direct 并行生命周期、progressive readiness 与 Managed admission 边界。
  - `BUSINESS_FUNCTION_MAP.md` 更新用户可见的中型任务加速、context sharding 和简单任务单 Agent 行为。
  - `CODE_STRUCTURE_MAP.md` 仅同步公开 Skill 版本；没有新增组件、scheduler、Graph 或 Runtime 层。
- exclusions:
  - 未新增 public Skill、固定 agent 角色、Workflow state machine、scheduler framework、Graph 功能或外部服务。
- verification:
  - 见 `reports/speed-first-parallelism/final-report.md`。

### 2026-08-09 — Foundation Correctness Patch

- change_scope:
  - 版本同步为 Wizard 4.4 / Code Map 1.3 / Business Map 0.8 / Runtime Foundation 1.1；公开 Skill 数量与内部 Module 数量不变。
  - Business Map 0.8 将显式 canonical key 作为 stable entity ID 输入；legacy ID rename 保持 identity，canonical collision fail closed。
  - `wuyong-graph-ir/v1` 分离稳定资料身份与具体观察记录，并为 GraphChangeSet 增加 `add_evidence`；node 删除要求显式 incident-edge 删除。
  - Wizard 4.4 的 `code_reference` 绑定 exact line/span、target file/symbol 与 relation-specific evidence，不再全文搜索 target。
  - Completion adapter 区分 verification/acceptance missing 与 failed：前者先 verify，后者只依据失败证据修复并重验。
- map_impact:
  - `CODE_STRUCTURE_MAP.md` 更新 Graph IR Evidence/ChangeSet 合同及 Skill 版本。
  - `CODE_LOGIC_MAP.md` 更新 evidence apply 顺序、exact-span 验证与 Completion 状态流。
  - `BUSINESS_FUNCTION_MAP.md` 更新 canonical business identity、collision 与 observation 投影。
- exclusions:
  - 未增加 query、extractor、GraphRAG、embedding、外部 Graph DB、Workflow Task Graph 或 public Skill。
- verification:
  - targeted、operation-count、Quick/Full 与最终 Scope Audit 见 `reports/foundation-correctness-patch/final-report.md`。

### 2026-08-09 — Scope Containment + Graph Engineering Foundation

- change_scope:
  - Wizard 4.3 / Runtime Foundation 1.0 将用户任务语义固化为 immutable Task Scope Kernel；user acceptance/non-goals/constraints/no-touch 不可由普通 update-session 改写，derived acceptance 仅可有来源地追加。
  - required support 改为 live code/compiler/test/runtime/schema/generated 或 fresh graph-edge 的结构化依据；自由文本 rationale、缺失/陈旧 edge 和 side quest 不能扩张 Scope。
  - 增加内部 scope-pressure contraction、completion stop 与 follow-up findings 语义，普通本地任务仍为 0 用户确认。
  - 新增未注册 `wuyong-graph-ir/v1` 单实现/schema，Code Map 1.2 与 Business Map 0.7 通过 legacy adapter 双向消费；没有新增 public Skill、Module 或 route。
  - Code Map 增加 Python AST extractor 与 regex candidate fallback；Business Map 增加 evidence-backed identity/alias/same_as/conflict/temporal 和六类 cross-domain bridge projection。
- map_impact:
  - `CODE_STRUCTURE_MAP.md` 更新内部 Graph IR owner、adapter 和版本拓扑。
  - `CODE_LOGIC_MAP.md` 更新 immutable Scope/evidence/stop 流与 Graph IR projection/query 流。
  - `BUSINESS_FUNCTION_MAP.md` 更新统一图谱交换、跨域能力及事实权限边界。
- verification:
  - Graph IR、Code adapter/extractor、Business adapter/bridge、Scope creep regressions、runtime operation counts、Quick/Full suite 以本提交最终报告为准。

### 2026-08-09 — Deterministic Runtime performance and complexity reduction

```yaml
commit: 本次 Runtime 性能重构提交（见 Git history）
change_scope:
  - Wizard 4.2 / Resume 0.4 / Workflow Runtime 3.2；Task Context 0.20、Verification Gate 1.1、Runtime Foundation 0.9
  - Scope current-session fast path、request-local observation profile、volatile ignored path pruning、repository active-write index 与 canonical audit reclassification
  - Verification Runner 复用流式 output digest，Gate 直接消费 FinalScopeAudit；661 LOC deployed Gate 镜像改为 path-anchored thin loader
  - Workflow 同一事务只做一次 authoritative artifact integrity validation；Resume 使用 metadata shortlist，分离 evidence dominance 与 recency
  - run_all_checks 建立 resource-class leaf DAG 与 Smoke/Targeted/Full 分层，删除 wrapper/aggregator 的重复 fixture
  - 删除无生成器和生产消费者的 Workflow capability `.source` sidecar，canonical `skill.capability.json` 保持唯一
  - 新增 runtime operation-count benchmark、complexity regression guard、hot-path contract 与可追溯性能报告
map_impact:
  CODE_STRUCTURE_MAP.md:
    - 更新 Skill 版本、Scope observation/profile、Verification thin loader、suite resource DAG 与 regression guard 拓扑
  CODE_LOGIC_MAP.md:
    - 更新 Observation/reclassification、current/legacy Session 分流、CommandEvidence+FinalScopeAudit、Resume shortlist 与测试分层
  BUSINESS_FUNCTION_MAP.md:
    - 投影轻量 baseline/final audit、0 普通确认、latest mismatch ambiguity 与性能回归用户价值
behavior_contract:
  ordinary_local_confirmation: 0
  force_push: block
  pr_creation: block
  no_touch: block
  repository_escape: block
  raw_secret_export: block
  production_payment_irreversible: gated
verification:
  - 见 reports/runtime-performance-reduction/final-report.md（最终命令、exit code、skip 与耗时）
```

### 2026-08-08 — Conservative gate final ownership and version projection

```yaml
commit: 本次保守 gate 简化提交（见 Git history）
change_scope:
  - discoverable Skill 版本投影同步到 Registry/VERSION 当前事实：Wizard 4.1、Resume 0.3、Code Map 1.1、Business Map 0.6、Workflow Runtime 3.1
  - process lifecycle 与 task-owned process identity 的 canonical owner 明确为 Execution Adapter；Policy serialized request 和 decision input 不再持有 ownership boolean 或 process lifecycle gate
  - Scope Drift Runtime 为完整性有效的 pre-v5 Session 增加内存归一化和下一次 CAS 原子持久化：旧合同 allowlist 到 semantics v3，校验 Dirty snapshot/per-path patch/baseline shape，保留旧 tracked/untracked/ignored baseline 的可比 fingerprint；缺失 branch 不猜测，只有 HEAD 未漂移且 live branch 精确匹配时绑定
  - expected write root 保持纯 advisory：后代无需预写授权，但不会自动分类为 requested change；Direct Session 的同仓并发冲突由 Scope repository-scoped active-write lease 按实际重叠路径串行化
  - Scope hard-boundary root 无论尾斜杠均递归匹配；Git stat-only tracked 噪声需有 baseline-HEAD 内容 Diff 才计入 actual changed files；ignored codex_context/codex_artifact 保持 runtime evidence 分类，不污染源码 Scope
  - legacy snapshot 若裁剪 hard-boundary volatile 根且没有内容 fingerprint，保持 fail-closed，不使用 mtime 冒充 no-touch preservation
  - final Scope audit 仅在确定性结果为 in_scope 时关闭 Session；blocked/unverified 保持 active 并沿用原 task-start baseline 复审
  - Windows/SafeNet 下完整 Scope wrapper 独立实测约 599 秒、聚合独占运行仍可触及 900 秒尾部；聚合计划将该 CheckSpec 的外层 containment 调整为 1200 秒并作为调度屏障运行，Scope 产品语义、Git oracle、子测试与其他 check timeout 均不变
  - Execution Adapter 的 localhost/thread/process identity 回归在 full 并发负载下出现一次失败但独立复跑 2/2 PASS；聚合计划仅把该 selftest 设为调度屏障，不改变 adapter runtime、process registry 或网络 oracle
map_impact:
  CODE_STRUCTURE_MAP.md:
    - 更新 5 个 discoverable Skill 的版本投影，不改变公开数量或依赖拓扑
  CODE_LOGIC_MAP.md:
    - 将 process start/observe/stop 的 trusted registry、identity match 与 record consumption 归 Execution Adapter
    - 投影 legacy Scope Session 迁移、保守 branch/HEAD reconciliation、exact-path 与 advisory-root 分类以及 Direct active-write lease
    - 投影 no-touch root 递归、status-only 内容复核与 Managed runtime roots 的 volatile evidence 边界
  BUSINESS_FUNCTION_MAP.md:
    - 用户仍可零额外确认停止 task-owned process，但确定性 ownership 边界由 Execution Adapter 提供
    - 明确旧 Scope Session 无二次确认恢复、expected root 不自动冒充 requested change，并保持 no-touch/unrelated drift 边界
    - 明确无尾斜杠 no-touch 仍递归，runtime context/artifact 不冒充普通源码变更
verification:
  - python -m json.tool reports/conservative-gate-removal/audit-before.json
  - python -m json.tool reports/conservative-gate-removal/before-after.json
  - python scripts/conservative_gate_metrics.py --starting-commit 815eadd004171af41220b8a63c3f71cb6cd8f1e2 --json-out reports/conservative-gate-removal/before-after.json --markdown-out reports/conservative-gate-removal/before-after.md --check
  - git diff --check -- scripts/conservative_gate_metrics.py reports/conservative-gate-removal docs/project-map
  - py -3 -X utf8 scripts/run_autonomy_pressure_selftest.py: PASS（13 behavioral scenarios；12 ordinary scenarios observed user_interactions=0；7 true-risk boundaries gated）
  - py -3 -X utf8 scripts/run_wizard_scope_lock_selftest.py: PASS（Scope core selftest、26 unit cases、runtime mirror sync）
  - py -3 -X utf8 scripts/run_all_checks_protected.py --mode quick --format json --summary-only --progress never: PASS（71 PASS、1 Windows symlink privilege SKIP、0 failure/timeout；首轮600秒Scope containment timeout保留为前序证据）
  - py -3 -X utf8 scripts/run_all_checks_protected.py --mode full --format json --summary-only --progress never: PASS（106 PASS、1 Windows symlink privilege SKIP、0 failure/timeout，2107.2s；前两轮Runtime并发失败/Scope 900秒timeout保留为前序证据）
```

### 2026-08-06 — GPT-5.6 Skill consolidation 当前架构投影

```yaml
commit: 本次提交
change_scope:
  - Workflow orchestrator was reduced to the deterministic admission/persistence/CAS/assignment/reconciliation kernel; supervisor prompts, generic slicing, role cohorts and duplicate closeout control were removed.
  - The uncalled `autonomous_dispatcher.py` initialize/attempt/result/reconciliation facade and its stale protected test were removed; Manifest coverage now binds `autonomous_loop.py` to the canonical loop and workflow-bridge suites, while `workflow_orchestrator.py` remains the sole runner.
  - Contract, bounded-recovery and reconciliation bindings now hash and validate canonical bytes from the same secure read, with race/TOCTOU regression fixtures.
  - Obsolete forced-workflow and V9 wizard-runtime-persistence aggregate checks were retired in favor of Workflow Runtime and Task Context canonical selftests.
  - Git-object inspection and five deterministic CodexMgr failures proved that the no-touch runtime imports `scripts/habit_agent_cleanup_gate.py::STATUS_VALUES`; retain only the four-value persisted completion-safety vocabulary as an unregistered compatibility script, while the Habit evaluator, CLI, route, dedicated selftest and never-existing source mirror remain absent.
  - discoverable Skill 从 8 个收缩到 5 个，旧 habit/loop/check-version 只保留集中 alias normalization
  - registered internal Module 从 30 个收缩到 8 个
  - Runtime Foundation/Execution 等确定性实现转为不注册的 internal-runtime package
  - Verification、Policy、Artifact Provenance、Task Context、Code Map 与 Business Map 能力合并
  - prompt-packs、无调用方的 agent-friendly project 通用脚手架、旧认知 Module、重复 facade 与旧 selftest 投影移除
  - `docs/slash-commands/` 整体删除：其安装器与 self-test 已退役，pickup/handoff/review/audit prompt 分别复制 Resume、Task Context、Verification 与 Skill Maintenance，并形成第二公开生命周期；Wizard/Resume 的 canonical Skill 入口不受影响
  - 孤立的 `someprompt/disabletui.md` 旧运维 prompt 已删除；它无调用方或确定性实现，并强制显式加载已退役 `wuyong-habit`
  - 组件删除的 supporting-file 闭环另含 8 个无调用 runner/script：agent-friendly starter、delegation retirement、session summary、Task Context unique-id、两项 Wizard delegation、session renewal gate 与 wizard task queue；它们不重复计入组件数
  - command_guard_engine 生命周期 facade 删除，命令/Git/publish 风险只归 canonical Policy engine
  - Policy Enforcer 升至 0.11：serialized request 永远不具 commit/push/publish/branch/destructive-shell 授权力，宿主授权只通过绑定 user-instruction SHA-256 的进程内 AuthorizationContext；destructive shell 另要求 exact target set 与 scope containment，broad/unknown/mismatch fail closed，获准执行也保持 `safe_command=false`
  - 普通 review/closeout 方法论 selftest 合并到 Verification、Artifact 与领域能力的确定性测试
  - 两个可重建旧 Habit 架构的 executable one-shot migration 及其 README 壳被删除；历史只由 Git/CHANGELOG 保留
  - 无确定生成器的 `internal-modules/module-versions.md` 重复版本投影被删除；版本事实只归 VERSION、机器 Registry、capability 与派生 Registry
  - component audit 扩为 78 个完整组件事实（24 delete / 27 merge / 18 retain / 9 retain-as-script-only），逐项覆盖 17 个根级 `scripts/*.py` 组件记录（9 delete / 7 merge / 1 retain-as-script-only；物理移除 16 个）；两个 `scripts/migrations/*.py` 删除组件、嵌套 dispatcher facade 与嵌套 legacy Task Context shared-memory helper 独立计数。before metrics 改由 starting commit 隔离复算；最终当前工作树时间戳与精确 line metrics 在提交前从同一脚本重新生成，不预写过期值
  - Verification Gate 由单一机器 policy 覆盖 13 类 independent-review trigger；高风险路径必须由注册的进程内 HostReviewVerifier 校验非序列化 host receipt，并 fail closed 绑定不同 reviewer/implementer、fresh-minimal context、固定 Git/task diff、Scope session 与 reviewer-owned evidence。普通低风险无 provenance 时为 not_required，bundled CLI 无 Host registry 时不得宣称高风险 PASS
  - Verification completion PASS 另需 context-bound single-use host route admission，绑定 route、review policy version/digest、matched triggers、normalization sources、instruction digest、repository identity/root、task、Scope Session 与完整 contract digest；随机 nonce 在验证尝试时先消费。序列化 false/省略不可降级，纯 JSON CLI 固定 unverified，跨上下文 replay、重复使用与逐字段 tamper 由负向测试阻断
  - Artifact Provenance 统一 canonical repo/context/artifact roots、repo-relative POSIX safe path、anchored size/object/ancestor identity、完整性闭包与真实 bytes secret scan；调用方自报 redaction 不具权威，仓库当前没有 restricted adapter，受限材料固定 fail closed
  - Code Map 前端 page/component 强制非空引用与闭包；Business Map 的 External Intake 复用 canonical 输入检查器，并以结构化 manual testcase/navigation schema 保留前端业务能力；空结论、review-required adoption、类型绕过与 vendor token 变体均有对抗 fixture
  - Scope late authorization 从每次 full-repository/per-dirty Git snapshot 改为 exact-target HEAD/case/path proof：约 1,400 个 Dirty Paths 的同机单样本由 clean target `>120s` timeout 降至 `0.677s`（2 次 instrumented `_run_git` + 1 次 case probe），dirty target 为 `1.021s`（3+1）；这是非 SLA 单样本。staged-only、untracked/ignored、symlink fingerprint、baseline/legacy ignored、session integrity 与 freeze 回归均保留，final audit 仍全仓复算
  - root Verification 的 10 秒 shared-deadline 测试在聚合计划中改为 `parallel_safe=false` 调度屏障；隔离复跑 228.3 秒整体 PASS，且不修改内部 deadline、outer containment 或全局 child timeout
  - 根级 behavior suite 的 quick 聚合 outer containment 从 420 秒调整为 900 秒，以覆盖“并行前段 → 独占 Verification → 并行后段”的完整调度生命周期；内部单项 300 秒 timeout、Verification deadline、69 项检查和 PASS oracle 均不放宽
  - Check Version 的真实 Git 关系回归在 Windows 上稳定需要约 213 秒；behavior wrapper 的该项 outer containment 从 180 秒调整为 360 秒，测试内部网络/进程 timeout、状态判定和 oracle 均不放宽
  - legacy invocation 的机器源保持按 alias 名称键控的 object；每项 `load_components` 是空 array。激活输出的 `legacy_aliases`、由标量 `route_modifier` 投影的 `requested_modifiers` 与 `normalization_records` 才是 array，测试同时阻断旧 Skill 加载、artifact 和额外确认
  - capability synthetic-root 为 domain trigger eval 复制当前 route engine；未知 Skill 负向 case 则改由 capability consistency validator 校验精确错误消息，避免 routing aggregate 因不完整内部 Module fixture 提前失败而产生假阳性
  - 删除未由生成器或一致性检查维护的 `generated_case_count` 手工精确投影；动态 repository-contract suite 继续保留 `>=2000` 与 case-id 唯一性 fail-closed 断言
  - Wizard strong-model 回归测试改为断言退役 route envelope 字段不存在，并验证 current `interaction_policy`、`parallelization_preference` 与 `delegation_fallback`；不把旧 `execution_decision` 或计划字段塞回生产 route
  - Task Context/Resume Python selftest runner 对 child producer 与 parent decoder 同时固定 UTF-8 并使用 strict decode，避免 Windows 父进程 UTF-8 mode 与子进程 ACP 不一致时把证据静默替换或返回空 stdout
  - Managed checkpoint 链改为直接消费 current Wizard route：Bridge、driver 与 receipt factory 只校验 managed execution/persistence/artifact、nested Policy、runtime skill 和布尔写权限；退役 `execution_decision`、`required_contract_fields`、`workflow_control_gate_status` 与顶层 authorization 副本不再构成准入条件，admission-v2 boundary、digest、receipt、state binding 与 CAS 一致性检查保持不变
  - Task Context current v4 增加 `snapshot.route == managed_workflow.route_id` 交叉绑定；保存、checksum 自洽的 Markdown 解析和 Resume 均 fail closed，legacy v3 只读兼容不变
  - 旧 Task Context `shared_memory_tool.py`、`templates/shared-memory/`、专用 self-test 与 `run_all_checks` 接线完整退役；HOT/WARM/COLD JSONL pool 不再形成第二 context lifecycle，canonical snapshot/resume links 与运行产物完整性分别由 Task Context 和 Artifact Provenance 保留
  - Workflow state 继续使用兼容旧版本的 `workflow-state.json.update.lock`；锁文件执行 path/descriptor identity、reparse、regular-file、single-link、POSIX owner/mode 校验，并以 30 秒非阻塞重试和稳定 `workflow_state_lock_timeout` 失败语义 fail closed
  - Workflow contract 与 work-unit 路径严格限制为仓库相对 POSIX 路径；result intake 使用 descriptor-bound read；assignment/result 状态机禁止 terminal 后 reopen 或覆盖，并允许同一 identity 的 `partial` 结果仅向最终结果推进一次
  - Task Context snapshot test helper 在任何 prepare/resume/write 前先执行 production absolute-root validation；relative-root 负向 case 断言零持久化，不再向仓库 ignored `workspace/.../codex_artifact` 泄漏测试状态
  - Verification 根 wrapper 的 canonical Host Review case 计数同步为当前 12 项；timeout-tree 与 leader-first 时限用例各自使用干净最小 Git fixture，保留 0.3 秒产品 deadline、10 秒 elapsed 断言、20 秒 outer containment 与逃逸 marker 检查，不用放宽门限掩盖累积 fixture 开销
map_impact:
  CODE_STRUCTURE_MAP.md:
    - 重建 public 5、internal 8、unregistered runtime、Registry 和平台存储拓扑
    - 明确 verification/test-evidence helper 不注册、不独立路由且不形成第二完成层
    - Verification Gate 增加 13 类 Review policy 与 Host registry provenance 边界，不增加 Module
    - Artifact Provenance 增加 anchored-read、digest-closure、secret-scan 与 restricted fail-closed 边界，不增加 Module
    - Scope Lock 的 canonical implementation 与 Runtime Foundation 镜像保持同一代码层；exact-target late-authorization 没有新增路由或控制层
    - 删除 Workflow Runtime 内未声明、无生产调用方的 dispatcher 第二 CLI；canonical runner 仍为 `workflow_orchestrator.py`
    - 删除旧 `templates/shared-memory/` 与 Task Context shared-memory helper；Task Context 当前结构只保留 canonical snapshot/CAS/lease/resume 安全存储
  CODE_LOGIC_MAP.md:
    - 重建 Direct 零持久化、Managed admission、Scope/Policy/Verification、CAS/resume 与 provenance 流
    - 明确 command guard facade 删除及 Policy/Verification 单一判定权
    - 精确投影 13 类独立 Review trigger 与 not_required/inconclusive fail-closed 边界
    - 精确投影 Host route admission、Artifact digest 闭包与 Code/Business canonical validator 路径
    - 区分 exact-target 写前授权快照与 full-repository 最终审计：前者只证明目标路径的绑定状态，后者仍从真实全仓 Diff 复算完成范围
    - 投影根级 Verification self-test 的 `parallel_safe=false` CheckSpec 与前后独占调度屏障，不修改测试内部 deadline
    - 区分 behavior quick 聚合的 900 秒 outer containment 与内部 child/Verification deadline；仅修复三阶段总预算不足，不弱化单项失败语义
    - 删除 dispatcher 的旧 slice-contract 状态生命周期；HMAC、预算、recovery、state seal、unknown outcome 与 Verification 只由 canonical Runtime/Verification suites 判定
    - Managed route → workflow admission → checkpoint driver → Task Context receipt 使用 current route 单一合同；旧 V9 route envelope 不再形成重复控制层
    - current v4 snapshot 顶层 route 与 receipt-bound managed route id 必须一致；独立 checksum 不能把不一致载荷升级为可恢复状态
    - 删除 HOT/WARM/COLD shared-memory 自动初始化与召回流；link-only resume 和 Artifact Provenance 是仅存的 canonical context/evidence 边界
    - Workflow state 锁、仓库相对路径和 assignment/result transition 均由 orchestrator 的确定性检查规则 fail closed；partial 不是完成证据，terminal result 不可重开或覆盖
  BUSINESS_FUNCTION_MAP.md:
    - 重建用户入口、内部确定性能力、地图/外部资料归属、成功边界与验证缺口
    - 明确旧 reviewer/closeout facade 不再形成重复控制层
    - 高风险 Review completion 增加 Host registry provenance，普通任务路径不增加 reviewer
    - 明确 restricted evidence 无 adapter 时失败，以及地图能力只在领域复合意图下 lazy-load
    - 记录大型 Dirty Patch 下 late authorization 的非 SLA 性能边界与 Direct Execution 不新增持久化的用户可见成本
    - Managed Workflow 不再暴露或维护第二 dispatcher 生命周期；用户可见 admission/resume/bounded-recovery 能力不变
updated_maps:
  - README.md
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
verification:
  - py -3 scripts/validate_internal_modules.py --format json
  - powershell -NoProfile -ExecutionPolicy Bypass -File wuyong-code-map/scripts/self-test.ps1
  - powershell -NoProfile -ExecutionPolicy Bypass -File wuyong-business-map/scripts/self-test.ps1
  - powershell -NoProfile -ExecutionPolicy Bypass -File wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/windows/self-test.ps1
  - py -3 -X utf8 scripts/run_task_context_selftest.py: PASS (71 run; 63 PASS, 0 FAIL, 8 POSIX-only SKIP; matching bound historical route id remains resumable, mismatched route fails closed; wrapper status PASS with 1 platform probe SKIP)
  - py -3 wuyong-task-resume/scripts/resume_task_selftest.py: PASS
  - py -3 wuyong-workflow-runtime/selftests/test_workflow_admission_contracts.py: PASS (11/11)
  - py -3 wuyong-task-wizard/internal-modules/wuyong-artifact-provenance/scripts/selftest.py: PASS (19/19)
  - py -3 scripts/run_wizard_scope_lock_selftest.py: PASS (exact-target late authorization and full-audit regressions)
  - py -3 scripts/sync_scope_guard_runtime.py --check: PASS (canonical/foundation mirror parity)
  - py -3 scripts/run_skill_pressure_contract_selftest.py
  - py -3 test/test_gpt56_skill_consolidation.py: PASS (12/12)
  - py -3 -m json.tool reports/gpt-5.6-skill-consolidation/component-audit.json
  - py -3 -m json.tool reports/gpt-5.6-skill-consolidation/before-after-metrics.json
  - git diff --check
  - py -3 wuyong-workflow-runtime/scripts/workflow_orchestrator_contract_selftest.py: PASS (15/15 on Windows; POSIX-only owner/mode branch not executed on this host)
  - py -3 test/test_autonomous_loop_runtime.py: PASS with platform skip (46 run; 45 PASS; 0 FAIL; 1 POSIX-only relative-executable/path-hash SKIP; Windows counterpart PASS)
  - py -3 -m unittest wuyong-workflow-runtime/selftests/test_host_runner_contracts.py: PASS (4/4 on Windows; fixed System32 taskkill case executed)
  - py -3 wuyong-workflow-runtime/scripts/workflow_runtime_selftest.py: PASS (7 canonical suites; bounded runtime reports its platform SKIP explicitly)
  - py -3 scripts/run_skill_capability_selftest.py: PASS (41/41)
  - py -3 scripts/run_strong_model_wizard_residual_selftest.py: PASS (51 active files)
  - report JSON/YAML parse、metrics 公式和 24-item deleted-component decision audit: PASS
  - stale shim retention/import wording repository `rg` audit: PASS（仅保留删除事实与负向守卫）
  - py -3 scripts/run_writer_system_migration_selftest.py: PASS
  - py -3 scripts/run_skill_map_consistency_selftest.py: PASS
  - py -3 scripts/run_project_init_routing_selftest.py: PASS
  - py -3 scripts/run_task_wizard_root_init_selftest.py: PASS
  - py -3 scripts/run_healthcheck_checkspec_selftest.py: PASS
  - py -3 scripts/run_healthcheck_checklist_selftest.py: PASS
  - py -3 scripts/run_decision_gate_selftest.py: PASS
  - py -3 scripts/run_git_policy_scope_selftest.py: PASS
  - py -3 wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/scripts/policy_selftest.py: PASS (207 cases)
  - py -3 wuyong-task-wizard/internal-modules/wuyong-verification-gate/scripts/selftest.py: PASS (12 task-scope-review fixtures; 2 Code Map context cases; 11 serialized provenance cases; 13 Host-boundary review-bundle cases; 12 canonical runtime contract/route/Review cases = 1 positive Host-route + Review integration + 6 full-contract route-binding tamper rejections + 5 invalid-contract fail-closed rejections; 1 Windows symlink capability SKIP)
  - py -3 scripts/run_route_engine_selftest.py: PASS (13 canonical independent-review trigger classes; ordinary bugfix not required)
  - py -3 -m unittest test.test_behavior_suites.RepositoryBehaviorSuites.test_check_version_skill_selftest: PASS under the 360s outer containment; inner Git/process timeouts, relation oracle and status semantics unchanged
  - py -3 scripts/run_activation_parser_selftest.py: PASS (canonical alias map object; runtime alias/modifier/normalization arrays; zero loaded components)
  - py -3 scripts/run_all_checks_protected.py --mode quick --format json --summary-only --progress never: PASS (69 checks; 68 PASS, 0 FAIL, 1 platform SKIP)
  - first protected full: 110 checks; 104 PASS, 5 FAIL, 1 SKIP。失败项为 session-summary、task-context-unique-id、codexmgr-delegation-contract、delegation-retirement-contract、agent-friendly-project-starter；均为仍加载/要求已删旧架构的 runner 接线，已通过删除旧 runner/接线、迁移 canonical runtime tests 与负向残留守卫修复
  - py -3 scripts/run_verification_gate_selftest.py: PASS（canonical Host Review 12 cases；timeout-tree/leader-first 使用独立最小 Git fixture，0.3/10/20 秒验收阈值未放宽）
  - py -3 scripts/run_all_checks_protected.py --mode full-install --format json --summary-only --progress never: PASS（1166.166s；105 个顶层检查；104 PASS、1 个 path-boundary platform SKIP、0 FAIL、0 partial/blocked/timeout/unverified）
  - pre-verification Scope audit: in_scope（1,914 actual/declared 精确匹配；漏报、虚报、未映射、blocked、out-of-scope、扩围和待决策均为 0；317 个任务前 ignored `.pyc` 当前状态按用户明确授权记为 waived_by_user，不等于 PASS）
residual:
  - `external-projects/` is an explicit no_touch historical projection; retired names there are not active Registry, installation, capability or routing facts.
  - `codexmgr/` is also explicit no_touch and still contains complete Habit-named UI, API and database implementation/schema/state surfaces; the active Skill consolidation does not claim repository-wide zero Habit residual.
  - Policy host-only `AuthorizationContext` prevents serialized self-authorization but still trusts host-process injection; cryptographic host/user-intent attestation remains outside the repository guarantee.
  - Independent-review authority likewise depends on a registered in-process HostReviewVerifier and non-serialized host receipt; production ships no default verifier, so the bundled CLI alone cannot claim high-risk PASS.
  - Workflow `runtime_agent_id|spawn_call_id` values are caller-provided identity references; Runtime validates structure, immutability and result binding but does not authenticate caller provenance or treat them as Host attestation.
  - Post-commit SHA/push/clean-tree evidence is recorded only after those actions actually run.
  - 并发审查期间子 Agent 误把 branch inspection 参数当命令执行，短暂创建本地 branch `8`；该 ref 已立即删除。最终 Git 复核确认当前分支为 main 且不存在 refs/heads/8；该事件不构成分支创建授权。
result:
  targeted: PASS
  task_context_windows: PASS（71 run；63 PASS、0 FAIL、8 项 POSIX-only SKIP；匹配绑定的 historical route 可恢复；未将 SKIP 伪报为 PASS）
  full_repository_gate: PASS（1166.166s；105 top-level checks；104 PASS、1 platform SKIP、0 FAIL）
```

### 2026-07-29 — Wizard 3.11 / Task Context 0.17 Windows canonical v4 安全存储

```yaml
commit: 尚未提交（用户未要求 commit）
scope_session: c2a79b3d3eda4b2ab55e426d278e7882
change_scope:
  - canonical v4 snapshot Windows 安全存储 adapter
  - project_context_snapshot 平台分派、CRLF 兼容和句柄生命周期
  - Windows junction/reparse、special-file、CAS 并发与原子替换回归
  - Task Context/Wizard 版本、capability、registry 与使用文档
map_impact:
  CODE_STRUCTURE_MAP.md:
    - 新增 windows_snapshot_storage.py 组件、依赖和平台分派事实
  CODE_LOGIC_MAP.md:
    - 新增 Windows verified-parent handle、reparse rejection、named mutex 与 handle-based atomic rename 链
  BUSINESS_FUNCTION_MAP.md:
    - F03 与 CurrentSnapshot 从 POSIX-only 扩展为 POSIX/Windows 平台原生 fail-closed 存储
verification:
  - py -3 test\test_project_context_snapshot.py
  - py -3 scripts\run_task_context_selftest.py
  - py -3 scripts\validate_skills.py
  - py -3 scripts\wuyong_skill_versions.py verify
  - py -3 scripts\validate_skill_capabilities.py
  - py -3 scripts\build_internal_module_registry.py --check
  - py -3 scripts\build_skill_capability_registry.py --check
  - py -3 scripts\run_all_checks_protected.py --mode quick
result:
  targeted: PASS（Task Context 67 项已运行：59 PASS、8 项 POSIX-only probe 按平台 SKIP；Task Context selftest PASS）
  registry_and_capability: PASS
  independent_security_review: NO FINDINGS
  quick_gate: FAIL（70 PASS / 2 SKIP / 3 FAIL）
  quick_gate_failures:
    - task-init-selftest：Windows symlink privilege WinError 1314，与本次快照 diff 无关
    - wizard-runtime-persistence-selftest：既有 workflow bridge 明确仍为 POSIX-only secure control-file reader
    - decision-gate-selftest：既有 stale-lock probe 返回 Decision state lock timeout
  scope_decision: 三项 quick failure 均不修改本次 canonical snapshot 路径，作为范围外既有 Windows 缺口记录
```

### 2026-07-28 — Wizard 3.10 新分支不可询问与 PR 创建永久阻断

```yaml
commit: 尚未提交（用户未要求 commit）
change_scope:
  - Wizard/README/AGENTS/cluster/prompt 的 Git 与发布授权合同
  - wuyong-task-wizard/internal-runtime/decision-gate/
  - wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/
  - scripts/{wuyong_route_engine.py,run_route_engine_selftest.py,run_git_policy_scope_selftest.py}
  - Wizard 与 Policy Enforcer 版本、capability、skill/internal registry
  - 三张工程地图与本 CHANGELOG
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - 只有用户当前指令显式要求创建新分支时才允许创建；commit、push、publish、PR、Worktree、隔离、并发或工具建议均不能推导授权。
  - 所有问题、选项、推荐、安全替代和提示都不得明示、暗示、建议、咨询创建或命名新分支；依赖新分支但缺少显式指令时直接 blocked。
  - Decision Gate 在创建 Session 前拒绝分支创建/命名问题及建议，不消耗用户交互次数。
  - Policy Enforcer 缺少从当前用户显式指令派生的 branch-creation-authorized 时硬阻断创建分支，不返回 needs_user_decision。
  - 创建 PR 永久禁止；Route Engine 和 Policy Enforcer 对 PR 创建请求直接 block，且不得转化为分支问题。既有 PR 的只读审查不受影响。
  - wuyong-task-wizard 版本升至 3.10；wuyong-policy-enforcer internal module 版本升至 0.9。
verification:
  - "python3 scripts/run_git_policy_scope_selftest.py：PASS。"
  - "python3 scripts/run_decision_gate_selftest.py：PASS。"
  - "python3 scripts/run_route_engine_selftest.py：PASS。"
  - "skill capability sync、8-skill registry 与 30-module registry 重建：PASS。"
  - "python3 scripts/run_all_checks.py --mode quick --format json --summary-only --progress never：74/75 PASS；唯一失败为任务前未修改的 wuyong-task-context macOS self-test，其本地受保护字节使 Windows installer 的 $env:USERPROFILE 固定文本检查失败。"
scope_decision: pre_verification_in_scope
verification_decision: focused_checks_passed_repository_quick_partial_due_preexisting_task_context_failure
map_notes:
  - "Wizard 与 Policy Enforcer 版本和执行支撑关系变化，故更新 CODE_STRUCTURE_MAP.md。"
  - "Decision question rejection、Route hard block、Policy token gate 和 Git/发布失败语义变化，故更新 CODE_LOGIC_MAP.md。"
  - "新分支不可询问与 PR 创建永久阻断是用户可见能力边界，故更新 BUSINESS_FUNCTION_MAP.md。"
```

### 2026-07-27 — Wizard 3.9 Decision、Scope 与 Task Compliance 合同修复

```yaml
commit: 尚未提交（用户明确禁止 commit）
change_scope:
  - wuyong-task-wizard/internal-runtime/decision-gate/
  - wuyong-task-wizard/internal-runtime/scope-lock/
  - wuyong-task-wizard/internal-modules/wuyong-codereview/
  - wuyong-task-wizard/internal-modules/wuyong-task-init/
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/{scope_guard.py,git_scope.py}
  - scripts/{wuyong_route_engine.py,run_*selftest.py}
  - test/test_wizard_scope_lock.py
  - Wizard 合同、版本、registry、根级导航与三张工程地图
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - Decision 交互预算绑定可信 task_interaction_id 和仓库身份；漏传 Session ID、改变 session_root 或调用方伪造计数都不能重置单任务 10 次上限。
  - Decision Session 支持 active、closed、expired、abandoned；锁只在持有进程不存在或租约过期且进程不可确认存活时原子回收。
  - Scope Contract v2 将业务 in_scope/out_of_scope 与 expected_write_paths、expected_write_roots、no_touch 路径边界分离，同时只读兼容 v1。
  - 可信已解决 Decision 回执可在首次产品写入前更新原 Scope Session；发生产品 Diff 后目标重解释和事后补授权均 fail closed。
  - 正式 Code Review 入口组合 Global Review 与 Task/Scope Compliance；Acceptance 和 Semantic Hunk 必须绑定同一 Scope Session、Verification context 与真实 task Diff。
  - Project Init 用 role 和 authoritySource 区分 Business Map 投影、用户维护权威输入与 proposal；基础初始化产物仍为五个。
verification:
  - "修改前 Python 3.11 full：146 PASS、5 SKIP、0 FAIL。"
  - "Decision Gate、Route Engine、Scope Lock、Task Compliance、正式 Code Review、Routing：全部 PASS。"
  - "Project Init E2E：37 PASS、0 FAIL、0 SKIP。"
  - "validate_skills、版本 verify、capability validate/sync、8-skill registry 与 30-module registry：PASS。"
  - "Python 3.11 quick：72 PASS、3 SKIP、0 FAIL。"
  - "Python 3.11 full 最终复跑：146 PASS、5 SKIP、0 FAIL。"
  - "SKIP 与修改前基线一致：未配置 Chrome access、未安装可选 CodexMgr fastapi 测试依赖、当前 macOS 不执行 Windows installer。"
  - "Windows platform boundary、Scope Guard 部署副本同步与 Verification Gate 部署检查：PASS。"
verification_decision:
  repository_checks: PASS_WITH_BASELINE_SKIPS
  task_result: PARTIAL
  reason: 用户合同规定任何跳过均不得包装为 pass
map_notes:
  - "新增 task_bound_gate.py 和 review_bundle.py，故更新代码结构地图。"
  - "Decision 生命周期、Scope v2 更新链、双方向 Review 合并和证据绑定发生变化，故更新代码逻辑地图。"
  - "交互预算、任务符合度与术语权威模型属于用户可见能力边界，故更新业务功能地图。"
```

### 2026-07-27 — Wizard 3.8 初始范围 ignored Dirty File 精确豁免

```yaml
commit: 尚未提交
change_scope:
  - wuyong-task-wizard/internal-runtime/scope-lock/scope_guard.py
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/scope_guard.py
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/verification_runtime.py
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/verification_gate_core.py
  - test/test_wizard_scope_lock.py
  - scripts/verification_deployed_copy_check.py
  - wuyong-task-wizard/internal-runtime/scope-lock/README.md
  - wuyong-task-wizard/SKILL.md
  - wuyong-task-wizard/README.md
  - wuyong-task-wizard/VERSION
  - wuyong-task-wizard/skill.capability.json
  - wuyong-skill-versions.md
  - skill-map.md
  - registry/wuyong-skill-capabilities.json
  - docs/project-map/CODE_STRUCTURE_MAP.md
  - docs/project-map/CODE_LOGIC_MAP.md
  - docs/project-map/BUSINESS_FUNCTION_MAP.md
  - docs/project-map/CHANGELOG.md
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - 初始具体路径或递归 expected_write_roots 中，Session baseline kind 为 ignored 的旧文件仍默认按 unauthorized_preexisting_dirty_file 阻断。
  - 只有用户通过 authorize-dirty-waiver 接受当前完整内容，并形成 file、Acceptance、authorization reference、baseline/current fingerprint 绑定回执后，才可补足未预列 authorized_dirty_files 的授权。
  - 未预列 authorized_dirty_files 的补授权例外不适用于 tracked/untracked；初始范围外、no_touch、未知 Acceptance、非当前 Changed File、过期或伪造回执继续 fail closed。
  - ignored 文件不从监控中移除，仍进入 Changed Files、Scope Map、Acceptance、预算、task_diff_sha256 与 Verification。
  - stateless evaluate 不信任 payload 自报的 ignored 分类；Verification Runtime/Gate 只通过 same-process live audit capability 绑定该分类、waiver 与当前指纹。
  - Unicode NFC/NFD 等价路径统一比较，删除态使用 missing 指纹；no_touch 与内容变化继续 fail closed。
  - Runtime Foundation 中 scope_guard.py 是 canonical 实现的逐字部署副本。
verification:
  - "TDD RED：新增真实 Git ignored Dirty File 场景后，旧实现唯一失败为精确 waiver 无法解除初始范围阻断。"
  - "TDD GREEN：python3 test/test_wizard_scope_lock.py：PASS；覆盖默认阻断、live ignored waiver、删除态 missing 指纹、Unicode NFC/NFD no_touch、范围外/伪造 stateless payload fail closed。"
  - "Scope Guard internal selftest、runtime sync --check、Wizard Scope Lock wrapper selftest：PASS。"
  - "verification_deployed_copy_check.py、run_verification_gate_selftest.py：PASS；覆盖 live ignored 分类投影、same-process capability、caller-forged 分类/waiver 和投影篡改阻断。"
  - "版本、skill-map、capability schema/sync、生成 registry、trigger/routing、三张工程地图：PASS；Wizard SKILL.md 为硬上限 300 行。"
  - "Python 3.11 quick：72 PASS、3 SKIP、0 FAIL；SKIP 为未安装可选 CodexMgr API 测试依赖。"
  - "Python 3.11 full：146 PASS、5 SKIP、0 FAIL；额外 SKIP 为未配置 Chrome access E2E 与 macOS 上的 Windows installer 测试。"
  - "独立安全复审：stateless 伪造、Verification 断链、Unicode no_touch、删除态和 missing-reason 问题已关闭；无剩余 Critical/Important。"
scope_decision:
  status: in_scope
  changed_files: 18
  unmapped_files: 0
  out_of_scope_files: 0
  blocked_files: 0
verification_decision:
  status: PASS
  waived_by_user: false
  failed_checks: 0
map_notes:
  - "没有增加、删除、移动文件或改变模块拓扑；CODE_STRUCTURE_MAP.md 仅同步 Wizard 3.8 版本事实。"
```

### 2026-07-27 — Wizard 3.7 关键决策与任务范围符合度

```yaml
commit: 尚未提交（用户明确禁止 commit）
change_scope:
  - README.md
  - AGENTS.md
  - WUYONG_SKILL_CLUSTER.md
  - skill-map.md
  - wuyong-skill-versions.md
  - wuyong-task-wizard/SKILL.md
  - wuyong-task-wizard/README.md
  - wuyong-task-wizard/VERSION
  - wuyong-task-wizard/skill.capability.json
  - wuyong-task-wizard/references/
  - wuyong-task-wizard/internal-runtime/decision-gate/
  - wuyong-task-wizard/internal-runtime/scope-lock/
  - wuyong-task-wizard/internal-runtime/verification/
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/scope_guard.py
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/assets/runtime/git_scope.py
  - wuyong-task-wizard/internal-modules/wuyong-codereview/
  - wuyong-task-wizard/internal-modules/wuyong-task-init/
  - wuyong-task-wizard/internal-modules/wuyong-vertical-slice-planner/
  - wuyong-task-wizard/internal-modules/wuyong-slice-contract/
  - wuyong-task-wizard/internal-modules/registry.json
  - registry/
  - scripts/
  - test/
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - Wizard 从 3.6 升为 3.7；discoverable Skill 保持 8，唯一公开任务入口不变，internal Module 保持 30。
  - Decision Gate 是 internal-runtime；普通任务零交互，第 1–10 次关键问题允许，第 11 次确定性阻断，且不复用 workflow max_iterations。
  - Scope Contract 向后兼容增加主要产物、in/out scope、约束、假设和决定摘要；Hash 与 Verification 自然绑定全部字段。
  - Task / Scope Compliance Review 与全局系统风险 Review 独立，Acceptance 缺失、额外行为、同文件夹带修改或范围外变更不能被另一方向通过掩盖。
  - project-init 仅投影已有统一术语和重要决策入口，不建立平行知识源、不创建空术语/ADR、不增加第六个强制产物。
  - 大任务切片记录依赖、演示/验证、业务价值和集成 owner；普通小任务不加载完整协议。
  - Runtime Foundation 中两份 Scope Guard 文件仅为 canonical 实现的必要逐字部署副本，
    由 sync_scope_guard_runtime.py 生成并做 SHA-256 一致性检查，不构成独立实现。
verification:
  - "Decision Gate、Route Engine、project-init routing、routing consistency、strong-model residual：PASS；Decision 1–10/第 11 次、证据字段、去重、临时 Session 与 max_iterations 隔离均由确定性自测覆盖。"
  - "Task / Scope Compliance：12 个固定 fixture 与多组 adversarial PASS；覆盖九类 finding、合同/audit/hunk 缺口 INCONCLUSIVE、out_of_scope glob、双 Review 仅双 PASS 可 PASS。"
  - "project-init E2E 与模块自测：36/36 PASS、0 failed、0 skipped；五产物、术语/决策投影、AGENTS 字节保真、freshness、未授权和幂等均覆盖。"
  - "Scope Lock、Verification deployed runtime、Scope Guard runtime sync：PASS；跨 session_root 单 active Session、扩围写前授权与部署副本 SHA-256 一致。"
  - "Wizard、codereview、vertical-slice-planner、slice-contract 模块自测：PASS；Wizard SKILL.md 为 300 行。"
  - "版本、capability sync/validate、skill/internal registry、trigger、routing、skill-map：PASS；8 discoverable Skills、30 internal Modules、唯一 public_entry=wuyong-task-wizard。"
  - "Python 3.11 quick：72 PASS、3 SKIP、0 FAIL；3 个 SKIP 为未安装可选 CodexMgr FastAPI 测试依赖，与修改前基线相同。"
  - "Python 3.11 full：146 PASS、5 SKIP、0 FAIL；除上述 3 项外，Chrome E2E 未配置显式开关/URL、Windows installer 在 macOS 跳过，与修改前基线相同。"
  - "validate_skills：0 error；仅 32 个 PowerShell 语法检查因当前 macOS 无 pwsh/powershell 而明确 WARN。"
  - "独立 fresh-minimal Decision/Scope、Compliance、Project Init、路由/公开边界和最终范围复审：均 CLEAN，无 blocker/high/medium。"
  - "git diff --check：PASS；最终 Scope audit 以实际 Changed Files 和 A1–A7 mapping 收口。"
scope_decision: in_scope
verification_decision: pass
```

### 2026-07-27 — Wizard 3.6 项目初始化编排

```yaml
commit: 尚未提交
change_scope:
  - README.md
  - WUYONG_SKILL_CLUSTER.md
  - wuyong-skill-versions.md
  - skill-map.md
  - wuyong-task-wizard/SKILL.md
  - wuyong-task-wizard/README.md
  - wuyong-task-wizard/VERSION
  - wuyong-task-wizard/skill.capability.json
  - wuyong-task-wizard/internal-modules/registry.json
  - wuyong-task-wizard/internal-modules/wuyong-task-init/
  - wuyong-task-wizard/references/internal-skill-coverage.md
  - wuyong-task-wizard/references/routing-matrix.md
  - wuyong-task-wizard/scripts/internal_module_loader.py
  - prompt-packs/agent-friendly-project.md
  - registry/wuyong-skill-capabilities.json
  - registry/wuyong-internal-module-capabilities.json
  - registry/wuyong-internal-module-capabilities.json.source
  - scripts/run_all_checks.py
  - scripts/wuyong_route_engine.py
  - scripts/run_project_init_routing_selftest.py
  - scripts/run_internal_module_routing_selftest.py
  - scripts/run_routing_consistency_selftest.py
  - scripts/run_skill_slimming_selftest.py
  - scripts/audit_skill_cluster.py
  - test/test_skill_function_contracts.py
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - README.md
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - wuyong-task-wizard 从 3.5 升为 3.6；discoverable Skill 数量保持 8，唯一公开任务入口不变。
  - internal module 数量从 29 增为 30；wuyong-task-init 只由 Wizard 的 project-init route 按需加载，不成为公开 Skill 或菜单项。
  - project-init 把用户目标归一化为 initialize、refresh 或 validate；普通 Bug、功能、测试、构建、只读分析、单独 code-map/business-map 请求不触发。
  - initialize 建立五个项目级配置；refresh 按目标刷新；validate 只读检查结构、引用、新鲜度、范围建议、命令、验证和 Agent 说明。
  - refresh 只更新显式 target 并保留其余 ownership；strict validation 拒绝嵌套错型、未知字段和无证据 verified 声明。
  - freshness 绑定 revision、模块版本、命令/验证来源、Code Map、Business Map 和 AGENTS 受管理段；stale/partial 不得伪装 pass。
  - wuyong-task-init 组合 wuyong-code-map 与 wuyong-business-map 的既有合同；Business Map bootstrap 动态读取权威模板和输入类别枚举，不复制图谱、知识格式或字段副本。
  - Code Map 空图谱不能成为 ready；Business Map 的空资料、结论或节点以及 review-required gap 保持 partial。
  - AGENTS.md 只绑定受管理段；标记外用户内容保留且可独立修改，受管理段损坏 fail closed。
  - 项目目录、.code-map、业务知识根和 AGENTS.md 受管理区域分别要求写入授权；项目画像、scope policy、地图、知识候选和 freshness 不授予当前或未来写权限。
  - agent-friendly prompt pack 继续保留 explicit optional gate、scaffold-authorized、写入授权、不自动 git init、不自动 commit / push、不创建 PR 自测合同。
verification:
  - "Python 3.9.6 与 Python 3.11.15（无 PyYAML）task-init E2E：24/24 PASS，0 failed，0 skipped；bundled examples 均可由 stdlib JSON 解析并通过对应 schema。"
  - "路径安全负向：Business Map root 与源码/测试/敏感路径重叠时零写；项目输入 symlink 在读取前阻断且外部 sentinel 不泄露。"
  - "Provider 副作用：恶意 PYTHONPYCACHEPREFIX 输入下 Code Map / Business Map 源码树新增 pyc 数为 0。"
  - "python3 scripts/run_project_init_routing_selftest.py：PASS；初始化、刷新、检查正向与普通任务/code-map/business-map 负向路由均通过。"
  - "版本、capability、skill/internal registry、trigger、routing consistency：全部 PASS；8 skills，30 modules。"
  - "Wizard、Code Map full flow、Business Map selftest：全部 PASS。"
  - "Python 3.11 quick：70 PASS，3 SKIP，0 FAIL；CodexMgr web-localonly/api-test-helpers/api-security 因未安装可选 fastapi test 依赖跳过，synthetic helper coverage 仍 PASS。"
  - "Python 3.11 full：144 PASS，5 SKIP，0 FAIL；除上述 3 项外，Chrome E2E 因未设置显式 E2E 开关/URL 跳过，Windows installer 因当前为 macOS 跳过。"
  - "git diff --check 与 JSON/Python 静态解析：PASS。"
scope_decision: pre_verification_in_scope
verification_decision: pass
```

### 2026-07-27 — Scope Guard 内容绑定用户决策治理

```yaml
commit: 尚未提交
change_scope:
  - wuyong-task-wizard/internal-runtime/scope-lock/
  - wuyong-task-wizard/internal-runtime/verification/
  - wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/
  - scripts/
  - test/
  - registry/
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: not_applicable
accepted_contract:
  - expected_write_roots 是递归初始授权和监控根，但不能覆盖 no_touch。
  - 初始具体路径及递归根后代不消耗 unexpected module budget。
  - 用户接受任务前 Dirty File 当前内容时，由当前 Scope Session 签发绑定文件 baseline/current fingerprint 的正式 receipt。
  - receipt.task_diff_sha256 只保留签发 provenance；被 waiver 文件自身变化使 receipt 失效，其他合法任务文件仍由完整任务 Diff 独立审计。
  - Verification 只接受同进程 live Scope audit capability，拒绝 caller 预载或拼装 receipt，并只输出不含 raw patch 的精确 receipt 投影。
  - 有效 Dirty waiver 的最终结论固定为 waived_by_user，不得声称原 Patch preserved 或 Verification PASS。
verification:
  - "Scope Guard canonical selftest：PASS。"
  - "Wizard Scope Lock contract test：PASS。"
  - "Scope Guard runtime sync check：PASS。"
  - "Verification Gate selftest 与 deployed copy check：PASS。"
  - "Runtime Foundation self-test：7/7 PASS。"
  - "quick：68 PASS，3 个环境性 SKIP，0 FAIL。"
  - "full：142 PASS，5 个环境性 SKIP，0 FAIL。"
  - "独立 security review：无阻断 finding。"
scope_decision: waived_by_user
verification_decision: waived_by_user
```

### 2026-07-27 — 工程恢复别名与 Runtime assignment 修复

```yaml
commit: 尚未提交
change_scope:
  - wuyong-task-resume/
  - wuyong-task-wizard/
  - wuyong-workflow-runtime/
  - external-projects/
  - scripts/
  - test/
  - registry/
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - README.md
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - wuyong-task-wizard 仍是唯一公开任务执行入口。
  - wuyong-task-resume 是唯一公开工程任务恢复别名；它只读校验当前项目 canonical v4 snapshot，并归一化回 Wizard resume/preflight。
  - Foundation assignment identity 必须端到端绑定 spawn request、assignment、runtime identity 与 result reference，exact replay 幂等而 mismatch fail closed。
  - 已做 digest 完整性绑定的 legacy v2 snapshot 不直接改写；残留检查只对 digest 匹配、结构位置受限的精确退休路径提供窄兼容。
verification:
  - "工程恢复别名、assignment identity、legacy v2 residual 与可选依赖专项：PASS。"
  - "quick：68 PASS，3 个环境性 SKIP，0 FAIL。"
  - "full：142 PASS，5 个环境性 SKIP，0 FAIL。"
scope_decision: waived_by_user
verification_decision: waived_by_user
```

### 2026-07-27 — Managed Workflow project-local 单快照持久化

```yaml
commit: 尚未提交
change_scope:
  - wuyong-task-wizard/internal-modules/wuyong-task-context/
  - wuyong-task-wizard/internal-modules/registry.json
  - wuyong-task-wizard/internal-modules/module-versions.md
  - wuyong-workflow-runtime/
  - wuyong-skill-versions.md
  - test/test-manifest.json
  - docs/project-map/
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_contract:
  - Direct Execution 固定零持久化，不加载 Task Context，不创建 task number、codex_context、codex_artifact 或 snapshot。
  - 只有 Managed Workflow admission 返回 contract-required/full-runtime、task_persistence_required=true 且路径边界可写时才创建快照。
  - Direct/non-managed 与 Managed control-only 是仅有的成功 no-op；blocked 或 route-not-ok 是失败且零写，单纯 route 名称不构成写入授权。
  - workflow_wizard_bridge 的 checkpoint context 四参数 all-or-none；提供时新增 exact checkpoint admission v1，以 domain-separated canonical JSON SHA-256 绑定 project/root/task/route/slice/intent/admission v2 decision。
  - checkpoint driver v3 从 canonical state path、安全重读并验证的 state/admission 自动物化 workflow checkpoint binding v1，把 workflow/run/slice/status 绑定到 admission digest；`--workflow-binding` 仅是可选 exact 一致性审计输入，生产调用方无需手工拼装。
  - checkpoint driver 实际入口为 wuyong-task-wizard/internal-modules/wuyong-task-context/scripts/wizard_context_checkpoint.py；最小顺序是 bridge bound admission → canonical state path/bytes SHA-256 → route/admission/snapshot 输入 driver，binding 仅可选审计，更新 CAS revision/digest 必须成对提供。
  - driver 校验 route/admission/自动物化 binding/state 后才生成 ManagedCheckpointAuthorization；提供的可选 workflow binding 审计对象若不完全一致则 fail closed。
  - receipt 不可序列化/持久化并绑定 project/task/root/route/admission/workflow/run/slice/status/state；save_snapshot 拒绝任一跨 identity replay 或不一致。
  - save_snapshot(..., authorization=receipt) 拒绝缺失/非工厂 receipt、CLI/JSON/低层 direct save、non-managed snapshot 和 identity/status 不一致。
  - receipt 只是 fail-closed API discipline / accidental-misuse guard，不是同进程 tamper-resistant security capability；任意同进程 Python introspection/object.__setattr__ 属信任边界内并可能绕过封装。
  - 唯一 current snapshot 位于 <IMPLEMENTATION_ROOT>/codex_context/<project_slug>/tasks/<task_id>/snapshot/current-context.md。
  - canonical workflow state 项目相对路径为 codex_artifact/aiskill-runtime/runs/<run_id>/workflows/<workflow_id>/workflow-state.json；顶层 workflow/run/slice 与 canonical path/bytes digest 经 binding/admission/snapshot/receipt 链校验，跨 project/task/route/slice/workflow/run/state namespace replay 失败且零写。
  - 每次 resume/list/validate 都以 O_NONBLOCK|O_NOFOLLOW anchored descriptor 重开 snapshot/state，读取前后复验 regular-file 类型、descriptor/path identity 和 size/mtime/ctime；state 另检查 16 MiB 并重算 SHA-256。
  - 首次保存 exclusive create，更新使用 revision + 完整 Markdown digest CAS，经验证和 fsync 后原子替换；不保留 backup/history。
  - snapshot 新写 schema 为 v4；legacy v3 只允许 resume/list/validate，继续写入必须使用新的 bound v1 admission、driver 自动物化 binding/v3 receipt 与 v3 revision/full-digest CAS，成功迁移为 v4。
  - v4 没有向下改写合同；回滚必须原样保留 v4 snapshot，并恢复或继续部署兼容 v4 读取的代码，禁止用旧 CLI、旧 schema 或覆盖写把 v4 降级为 v3。
  - Workflow Runtime 2.2 的 Linux/Windows agent-result-cache store/lookup fixture 是 Foundation 结果绑定字段与 verified_completion=false 合同的跨平台兼容回归，不是 Supervisor/control-plane 扩展。
  - domain-separated SHA-256 是无密钥完整性绑定，不是签名/HMAC，也不提供 nonce/freshness；不能单独认证整体输入改写者或拒绝同一 exact binding 的旧 packet，外部真实性需可信签名/attestation。
  - snapshot 只保存 bounded summary/control block 和 cleaned links；raw evidence 与 secret 不进入 Markdown context。
  - 完成态要求双重 authority：snapshot completed|closed 的 validation pass/completed、pending=[]、blockers=[]、acceptance 全 pass，与 workflow state closed_done/done 必须同时成立。
evidence_basis:
  - project_context_snapshot.py 的安全单快照实现
  - Wizard route/loader persistence contract
  - Task Context 0.16 与 Workflow Runtime 2.2 capability metadata
verification:
  - "managed-persistence-doc-sync-20：目标文件 git diff --check：PASS。"
  - "managed-persistence-doc-sync-20：python3 scripts/docs_list.py：PASS。"
  - "managed-persistence-doc-sync-20 未运行实现测试；实现行为由 root integration 验证。"
  - "hardening docs-only：python3 -m json.tool 双份 test manifest + cmp：PASS。"
  - "hardening docs-only：目标文件 git diff --check：PASS。"
  - "pre-hardening observation：python3 test/test_project_context_snapshot.py 曾 PASS（41/41），不能证明本次 hardening。"
  - "pre-hardening observation：route/internal routing/capability 检查曾 PASS，不能证明本次 hardening。"
  - "pre-hardening observation：python3 scripts/wuyong_skill_versions.py verify 曾因不属于本切片的未跟踪根目录 wuyong-task-resume 而 BLOCKED。"
  - "先前 hardening docs-only slice 未重跑实现测试；本次 checkpoint binding sync 已完成当前实现回归。"
  - "checkpoint binding sync：workflow admission contracts 17/17 PASS。"
  - "checkpoint binding sync：project context snapshot 61/61 PASS。"
  - "standard aggregation sync：61 项 project context snapshot 专项测试已由 scripts/run_task_context_selftest.py 接入 run_all_checks 的 task-context-selftest；17 项 workflow admission contracts 已由 scripts/run_workflow_runtime_selftest.py 接入 workflow-runtime-selftest。"
  - "checkpoint binding sync：wizard runtime persistence selftest PASS。"
  - "checkpoint binding sync：route engine 与 internal module routing selftest PASS。"
  - "derived binding sync：driver 从 canonical state/admission 自动物化 binding；matching --workflow-binding 仅作可选审计。"
  - "derived binding sync：双份 test manifest JSON 校验与 byte-for-byte parity PASS；登记路径 14 项全部存在。"
  - "derived binding sync：docs_list 与 docs-list selftest PASS（现有 missing front matter warnings 保留）。"
  - "derived binding sync：repository contracts 11760/11760 PASS。"
  - "derived binding sync：Wizard internal Test Evidence selftest 9/9 PASS。"
  - "final operational docs：python3 scripts/docs_list.py PASS（仅保留现有 missing front matter warnings）。"
  - "final operational docs：授权的 5 个 Markdown 文件 git diff --check PASS。"
hardening_implementation_verification: pass
verification_decision: pass
```

### 2026-07-26 — 工程地图 bootstrap

```yaml
commit: 本次地图 bootstrap 提交（见 Git history）
baseline_commit: 880ca1c8323436e9cb526d0f04750096721fc4a5
change_scope:
  - AGENTS.md
  - docs/project-map/README.md
  - docs/project-map/CODE_STRUCTURE_MAP.md
  - docs/project-map/CODE_LOGIC_MAP.md
  - docs/project-map/BUSINESS_FUNCTION_MAP.md
  - docs/project-map/CHANGELOG.md
map_impact:
  code_structure: created
  code_logic: created
  business_function: created
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - README.md
  - CHANGELOG.md
reason:
  - 建立全工程代码拓扑、执行逻辑和业务能力的长期 AI 导航。
  - 在 AGENTS.md 固化每次仓库变更的地图影响审查和同步要求。
evidence_basis:
  - 当前源码和 Git tracked file inventory
  - wuyong-skill-versions.md
  - wuyong-task-wizard/internal-modules/registry.json
  - README.md / AGENTS.md / WUYONG_SKILL_CLUSTER.md / skill-map.md
  - install scripts / run_all_checks.py / component contracts
verification:
  - "Markdown 相对链接检查：PASS（6 个文件，13 个链接）"
  - "git diff --check -- AGENTS.md docs/project-map：PASS"
  - "python3 scripts/wuyong_skill_versions.py verify：PASS（OK）"
  - "python3 scripts/run_strong_model_wizard_residual_selftest.py：PASS（1783 个可读文件）"
  - "python3 scripts/run_all_checks.py --mode quick --format json --summary-only --progress never：PASS（70/70）"
```

### 2026-07-26 — 独立 review 修正

```yaml
commit: 本次独立 review 修正提交（见 Git history）
reviewed_commit: 8e765b701c6221e89c15467e8f120aa07f1a62db
change_scope:
  - docs/project-map/CODE_STRUCTURE_MAP.md
  - docs/project-map/CODE_LOGIC_MAP.md
  - docs/project-map/BUSINESS_FUNCTION_MAP.md
  - docs/project-map/CHANGELOG.md
map_impact:
  code_structure: updated
  code_logic: updated
  business_function: updated
updated_maps:
  - CODE_STRUCTURE_MAP.md
  - CODE_LOGIC_MAP.md
  - BUSINESS_FUNCTION_MAP.md
  - CHANGELOG.md
accepted_findings:
  - 把 Change Impact Review 和地图同步放到最终 Verification Gate 之前。
  - 把已授权的发布动作放到 Final Reporting 之前，使报告包含真实发布结果。
  - 明确 CodexMgr 前端可写 task queue metadata，但不能直接执行工程动作。
  - 为本修正提交建立独立地图变更记录，不与 bootstrap 记录混合。
  - 仅在存在仓库 Diff 时执行地图同步；只读任务不写地图或变更账本。
  - 使用 Scope Session 的本任务 actual_changed_files 分流，不把任务前 Dirty Patch 当作任务变更。
  - 仅在 Mouse Skill 本仓维护时同步本目录，其他目标仓库服从各自合同。
  - 只有 Verification decision=pass 才允许进入发布，非 PASS 直接 Final Reporting。
  - 统一 Managed Workflow 详细逻辑和业务场景与主生命周期的影响审查、地图同步和最终 Gate 顺序。
evidence_basis:
  - Wizard 和仓库的 Verification Gate / Final Reporting / Publish 合同
  - codexmgr/frontend/src/api/client.ts
  - codexmgr/frontend/src/components/TaskQueueModal.tsx
  - codexmgr/backend/codexmgr/app.py
  - 五轮独立 Codex commit review
review_resolution: 已逐项核对并落实接受项
verification:
  - "Markdown 相对链接检查：PASS（6 个文件，13 个链接）"
  - "git diff --check：PASS"
  - "python3 scripts/wuyong_skill_versions.py verify：PASS（OK）"
  - "python3 scripts/run_strong_model_wizard_residual_selftest.py：PASS（1783 个可读文件）"
  - "python3 scripts/run_all_checks.py --mode quick --format json --summary-only --progress never：PASS（70/70）"
publish_rule: amend 后的完整修正提交必须在 push 前重新通过独立 commit review
```


## 2026-11-06 外部 Skill 实际能力合成

- Less AI Tone 0.4.0 完整合入四源编辑操作、原检测／报告代码与逐阶段真实宿主执行。
- 新增 Image 0.1.0，实际生成／编辑与同进程 API 授权；Wizard 4.34.0 接入12项公开能力。
- Diagram Designer 0.10.0 合入291固定源资源和六个真实操作；CLI-Anything独立代码入包；HTML 0.1.4补齐实际导出与视频入口。
- 现役9来源统一固定版本、原文件摘要、能力与升级影响判断；历史源不纳入。
