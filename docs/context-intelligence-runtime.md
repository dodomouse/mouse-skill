# 上下文智能管理运行期协议

本协议是 aiskill 的内部控制平面能力，不是新的 skill、不是新的用户入口，也不是对 Headroom 或其他第三方项目的源码接入。用户仍然只需要使用 `$wuyong-task-wizard`。

## 解决的问题

- 长任务上下文膨胀，导致 resume 加载过多或漏加载。
- 多 Agent 重复读取同一批 README、搜索结果、代码地图或子报告。
- 低价值日志、安装输出、构建成功输出浪费上下文预算。
- diff、接口、协议、数据库、业务规则、测试断言、安全策略、审查证据或错误堆栈被摘要误伤。
- 高风险结论只有压缩摘要，没有原文链接。
- 压缩失败、漏看原文、重复读取和错误加载策略无法沉淀为 proposal。

## 运行流程

1. `task-wizard` 新任务、resume 或同一任务 preflight 时调用 Context Intelligence Preflight。
2. `task-context` 确保 `TASK_CONTEXT_ROOT/shared-memory/` 已初始化。
3. observation intake 先用 `context_observation_compressor.py` 分类、判定风险、压缩或索引。
4. raw evidence 写入 `ARTIFACT_ROOT`，摘要、索引、manifest、links 和 metadata 写入 `CONTEXT_ROOT` 或 `TASK_CONTEXT_ROOT/shared-memory/`。
5. `context-budgeter` 读取 shared-memory 和 `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/profiles/context-policy/*.json`，输出 `Context Load Plan`。
6. playdown / habit-full 子 Agent 启动前读取 `shared-memory/hot.md` 和 dedupe 索引。
7. 子 Agent 发现事实后写 `agent-findings.jsonl`，需要原文时写 `recall-requests.jsonl`。
8. 主控合并子 Agent 结果时按 `dedupe_key` 合并 `evidence_refs`，保留 `conflict`。
9. 最终输出前，`evidence-guardian` 执行 Evidence Compression Gate，阻止 summary-only 高风险结论。
10. closeout 阶段汇总压缩事件、shared-memory、recall、evidence gate 和 correction proposal。

## 文件位置

- `ARTIFACT_ROOT`：raw evidence、raw logs、trace、截图、录屏、JSON dumps、二进制证据。
- `CONTEXT_ROOT`：compressed observation、summary、manifest、ledger、artifact links。
- `TASK_CONTEXT_ROOT/shared-memory`：跨 Agent 共享摘要、索引、manifest、links、hash、dedupe metadata。
- `TASK_CONTEXT_ROOT/self-improving`：压缩失败、漏看原文、重复读取和加载策略问题的 proposal。

## 禁止压缩内容

以下内容不能被普通摘要替代，只能索引并保留 `artifact_link` 或 `source_reference`：

- code diff；
- 接口定义；
- 协议字段；
- 数据库字段和 schema；
- 配置文件；
- 业务规则；
- 测试断言；
- 安全策略；
- 审查证据；
- 错误堆栈；
- 用户明确要求保留的原文；
- project-specific 业务链路证据。

## 多 Agent 规则

- 子 Agent 启动前只默认加载 `shared-memory/hot.md`。
- `warm.md` 只能由 `context-budgeter` 按 profile 命中后加载。
- `cold-manifest.json` 默认只读索引，不加载正文。
- 已存在的 `dedupe_key` 不重复读取，除非需要 raw recall。
- 子 Agent 输出写入 `agent-findings.jsonl`，不把 raw payload 写入 shared-memory。
- 需要原文时写 `recall-requests.jsonl`，由主控按 `artifact_link` / `source_reference` 召回。
- 对冲突结论写 `conflict` 字段，不强行合并。

## 最终输出前规则

- high / critical claim 必须有 raw evidence link。
- summary-only high risk claim 不允许通过。
- forbidden content 被 `compression_status=compressed` 时 gate 失败。
- `recall_required_before_final` 未满足时，不能宣称完全完成。
- correction-memory 只生成 proposal；修改 `AGENTS.md` / `SKILL.md` 必须用户确认。

## 内部脚本

- `scripts/context_intelligence_runtime.py preflight`：初始化 shared-memory，并输出 Context Intelligence Preflight。
- `scripts/context_intelligence_runtime.py agent-start`：生成子 Agent 启动上下文包。
- `scripts/context_intelligence_runtime.py closeout`：汇总 Context Intelligence Closeout。
- `wuyong-task-context/scripts/shared_memory_tool.py`：维护 shared-memory。
- `wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/context_load_plan.py`：生成 Context Load Plan。
- `wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/scripts/evidence_compression_gate.py`：检查压缩证据是否支撑结论。
- `wuyong-task-wizard/internal-modules/wuyong-correction-memory/scripts/context_correction_proposal.py`：生成 proposal-only 纠错记录。

这些脚本是 `wuyong-task-wizard`、playdown、closeout 内部调用点，不是用户需要记忆的新入口。macOS / Linux 示例使用 `python3`，Windows 使用 `py -3` 调用相同脚本。路径参数必须使用运行时解析出的 root，不写死 `/`、`\` 或本机绝对路径；helper 不联网、不读取 raw artifact body 做 closeout 汇总，也不把 raw evidence 写入 `CONTEXT_ROOT` / `TASK_CONTEXT_ROOT`。
