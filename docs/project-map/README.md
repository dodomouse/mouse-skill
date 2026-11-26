# Mouse Skill 工程地图

本目录是 Mouse Skill 的长期工程地图入口，回答三个稳定问题：

1. 工程由什么组成，各部分如何依赖；
2. 请求如何经过授权、执行、验证和发布；
3. 工程向用户提供什么能力，这些能力由哪些实现支撑。

地图是面向维护者和 AI 的当前状态投影，不替代源码、registry、测试或运行证据。

## 地图集合

| 文件 | 回答的问题 | 必须同步的变化 |
| --- | --- | --- |
| [`CODE_STRUCTURE_MAP.md`](./CODE_STRUCTURE_MAP.md) | 代码和资料分布在哪里，入口与依赖方向是什么 | 目录、组件、入口、依赖、registry、事实源 |
| [`CODE_LOGIC_MAP.md`](./CODE_LOGIC_MAP.md) | 任务、安装、验证、发布等关键逻辑如何流转 | 执行链、状态、数据流、授权、失败语义 |
| [`BUSINESS_FUNCTION_MAP.md`](./BUSINESS_FUNCTION_MAP.md) | 用户能完成什么，能力边界和验证缺口是什么 | 用户能力、场景、业务对象、公开入口、边界 |
| [`CHANGELOG.md`](./CHANGELOG.md) | 架构、逻辑或业务地图事实如何变化，如何验证 | 只有地图事实或本目录治理合同变化时追加 |

## 当前快照

```yaml
snapshot_date: 2026-11-25
baseline_commit: 880ca1c8323436e9cb526d0f04750096721fc4a5
repository: mouse-skill
public_entry: wuyong-task-wizard
supported_hosts: [codex, claude-code, gemini]
installable_skill_count: 11
internal_module_count: 7
runtime_companions: [graphify, code-review-graph, codegraph, archify, xerj, moli]
```

`baseline_commit` 是本目录首次建立时的读取基线。后续事实新鲜度以 Git 历史、
[`CHANGELOG.md`](./CHANGELOG.md) 和地图中引用的当前事实源共同判断，不要求文档自引用其
所在提交的 SHA。

## 事实源优先级

发生冲突时按以下顺序核对，地图本身不是最高事实源：

1. 当前源码、可执行脚本、测试和实际运行证据；
2. [`wuyong-skill-versions.md`](../../wuyong-skill-versions.md) 与各 Skill 的 `VERSION`；
3. `wuyong-task-wizard/internal-modules/registry.json` 与各 Module 的
   `module.capability.json`；
4. [`README.md`](../../README.md)、[`AGENTS.md`](../../AGENTS.md)、
   `wuyong-task-wizard/SKILL.md` 和当前架构规范；
5. `registry/*.json` 等生成索引；
6. 本目录工程地图；
7. release note、upstream audit、运行期 context 和历史输出。

## 维护依据

地图只说明当前结构、流程、用户能力和限制。发生冲突时，以当前源码、Registry、完整性清单、
安装脚本和可执行验证结果为准；字段级细节保留在对应组件中。Archify 的运行来源由
`external-projects/provider-catalog.json`、`external-projects/provider-lock.json` 与统一 Provider Manager 共同确定；
旧 `.wuyong-third-party/archify` 位置只在兼容周期内经身份核对后解析。

## 维护流程

只有变更涉及架构拓扑、执行/授权/状态/验证链、用户能力边界或地图治理合同时执行以下闭环；
普通小 Bug、局部测试或无地图事实变化的修改不强制预加载本目录，也不制造 CHANGELOG 噪声：

1. 按变更风险读取相关地图：结构/拓扑读 Structure，执行/状态读 Logic，用户能力读 Business。
2. 依据真实 diff 判断结构、逻辑、业务能力是否变化。
3. 同一提交更新受影响地图；不受影响时不制造时间戳噪声。
4. 只有地图事实变化时在 `CHANGELOG.md` 追加记录，列出变更范围、实际受影响地图和验证命令。
5. 验证后重新检查真实 diff；验证命令产生合法 snapshot/generated/formatter/golden 等变化时分类纳入并重跑受影响验证，只有越界、`no_touch` 或 unrelated change 阻断。
6. commit 前检查地图链接、事实源引用、`git diff --check` 和与风险匹配的仓库检查。

### 地图影响判定

| 变更信号 | 结构地图 | 逻辑地图 | 业务地图 |
| --- | --- | --- | --- |
| 新增/删除/移动目录、Skill、Module、入口或 registry 项 | 必须更新 | 视执行链影响 | 视用户能力影响 |
| 调用链、状态机、数据流、授权、错误处理或验收条件变化 | 视依赖变化 | 必须更新 | 视行为变化 |
| 用户目标、公开能力、场景、业务对象或限制变化 | 视实现位置 | 视行为链 | 必须更新 |
| 仅测试内部重构且行为、结构、覆盖合同不变 | 通常不更新 | 通常不更新 | 通常不更新 |
| 仅修正文案且不改变规范语义 | 通常不更新 | 通常不更新 | 通常不更新 |

“通常不更新”不要求写地图或 CHANGELOG；最终报告简短说明地图无事实变化即可。

## 地图边界

- 本目录描述稳定架构级结构和行为，不复制全部符号、测试用例或脚本清单。
- symbol/file 级影响分析由 `wuyong-code-map` 的确定性图谱工具承担。
- `codex_context/`、`codex_artifact/` 和 `output/` 是运行或历史产物，不是当前产品合同的
  默认事实源。
- `upstream-audits/`、`reports/` 只用于追溯，不能覆盖当前入口和 registry。
- 静态源码能证明实现存在，但不能自动证明真实运行、业务效果或外部集成已验证。
- 地图不得保存 secret、cookie、token、私钥、私有 session 或 raw evidence。
