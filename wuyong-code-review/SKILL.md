---
name: wuyong-code-review
description: 当用户需要审查代码差异、全量代码或指定故障线索，并要求可核对范围、覆盖率、发现项与验证状态时使用。
---

# Wuyong Code Review

`wuyong-code-review` 固定一次代码审查运行（Review Run）的范围、版本、外部工具选择、覆盖率和发现项合同。外部 Provider（提供候选分析结果的受管理工具）不拥有最终结论。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
public_execution_entry: wuyong-task-wizard
normalization_target: task-wizard+route_modifier=code-review
```

## 唯一生命周期

用户可以直接调用 `$wuyong-code-review`，但调用必须归一化为既有 `$wuyong-task-wizard` 生命周期并附加 `route_modifier=code-review`。本 Skill 不创建第二个会话、Scope Session（记录任务写入基线与范围的既有机制）、恢复状态、发布流程或最终报告。

Wizard 继续负责指令分析、风险分类、授权边界、按需运行时准入、验证和最终报告。本 Skill 只提供稳定的审查数据合同；整个任务是否完成仍由现有 Verification Gate（依据真实命令和运行结果判定任务状态的组件）决定。

## 三种模式

- `DELTA`：两个版本、当前工作区相对基线或一次实际差异审查。必须先取得 actual diff（实际变化文件集合），默认由 `code-review-graph` 提供结构影响候选，`CodeGraph` 只补充精确符号和调用关系。
- `FULL`：全量代码审查。全仓图构建不等于逐行语义审查；必须分别报告静态扫描、图提取和语义审查覆盖率，以及未覆盖分区。
- `TARGETED`：指定模块、业务功能、故障描述或 Bug 线索。必须有至少一个非空目标选择器，并沿 Business Map、代码业务关联、Code Map、精确符号和测试或运行结果收敛。

分别在模式命中时完整读取：

- `references/delta-review.md`：只有 `DELTA` 审查时读取。
- `references/full-review.md`：只有 `FULL` 审查时读取。
- `references/targeted-review.md`：只有 `TARGETED` 或 Bug 定位时读取。

条件指针由 `registry/context-pointers.json` 的 `load_when` 条件维护；不得在启动时读取全部 references。

## 稳定合同

`schemas/review-run-v1.schema.json` 定义 Review Run，至少绑定：

- 模式、工作区、base/head、Scope 和 actual diff；
- 主要 Provider 与最多一个结构交叉检查 Provider；
- Code Map、Business Map 和 Architecture revision；
- 静态扫描、图提取、语义审查覆盖率；
- Finding、验证状态、未覆盖区域和剩余风险。

`schemas/review-finding-v1.schema.json` 定义 Finding（具体问题候选），包含代码位置、受影响对象、证据引用、失败场景、验证建议、新鲜度和测试状态。

运行合同创建与校验：

```bash
python3 wuyong-code-review/scripts/review_run.py create \
  --mode DELTA \
  --workspace-root <ABSOLUTE_PROJECT_ROOT> \
  --review-run-id review:<STABLE_ID> \
  --output <ARTIFACT_ROOT>/review-run.json

python3 wuyong-code-review/scripts/review_run.py validate \
  --input <ARTIFACT_ROOT>/review-run.json \
  --format json
```

Finding 归一化：

```bash
python3 wuyong-code-review/scripts/finding_normalizer.py normalize \
  --input <ARTIFACT_ROOT>/candidate-finding.json \
  --output <ARTIFACT_ROOT>/finding.json
```

脚本只创建或校验合同，不调用 Provider、不改代码地图或业务地图，也不创建 Wizard 会话。

## 状态升级规则

允许的 Finding 状态为：`candidate`、`likely`、`reproduced`、`verified`、`dismissed`、`needs_runtime_evidence`。

- Provider 输出最多为 `candidate` 或 `likely`；Provider 风险分数、置信度、影响范围、测试缺口或聚类结果不能升级为 `reproduced` 或 `verified`。
- 确定性规则命中必须同时保存规则标识和实际证据；没有运行证据时仍不能声称问题已复现。
- `reproduced` 必须有运行证据且记录已观察到复现。
- `verified` 还必须满足 Finding 自身的验证合同；这仍不等于整个任务完成。
- stale（已过期）或新鲜度未知的数据最多支撑 `candidate`。

`finding_normalizer.py` 对越级状态执行确定性降级并记录原因，不把外部工具报错改写为成功。

## 权责边界

- Code Map 负责代码节点、当前实现证据、确定性影响查询和新鲜度。
- Business Map 负责业务事实和正式代码业务关系的采用；Review 只读取受允许的联合投影。
- Architecture 负责 current/target/delta 边界与允许依赖。
- 外部 Provider 只产生候选结果，不能直接写入上述事实。
- Provider 缺失时保留模型原生读代码和内建 Code Map 能力，并准确报告 unavailable、覆盖缺口与剩余风险；普通任务不联网安装或升级 Provider。
- 原始 Provider 输出只进入 `ARTIFACT_ROOT`，长期上下文只保留有界摘要和产物链接。

## 停止与诚实报告

- 无法确定 `DELTA` 的 base/head 或 actual diff：相关审查为 `blocked` 或 `unverified`，不得改报 FULL。
- `TARGETED` 没有目标：`blocked`。
- 结果被截断、存在不支持语言或未审分区：覆盖率不得写 `complete`。
- Code Map 或 Provider 索引 stale：高置信度结论停止升级，Finding 保持 `candidate`。
- 没有真实测试、构建或运行结果：不得写 `reproduced`、`verified` 或任务 `pass`。

## 最低验证

```bash
bash wuyong-code-review/scripts/self-test.sh
python3 -X utf8 -B wuyong-code-review/selftests/code_review_selftest.py
```

退出码为 0 才能证明本 Skill 的离线合同测试通过。测试覆盖三种模式、诚实覆盖率、Provider 越级降级、运行证据升级和 schema 文件可解析。计划、未执行清单、Provider 原始置信度或未核验的代理结论都不是通过证据；未运行命令时必须报告 `unverified`。
