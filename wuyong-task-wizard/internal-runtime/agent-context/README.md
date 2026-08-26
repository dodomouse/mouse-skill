# Agent Context Runtime

`agent-context` 是 Wizard 内部的只读数据包，不是公开 Skill、内部 Module、知识库、Graph owner
或 Managed Task Context。它只从当前项目已存在的三类投影中生成当前任务所需的小型上下文：

- Code Map：优先读取 `wuyong-graph-ir/v1`，并兼容项目当前
  `.code-map/code-map.json` 与 legacy `.code-map/graph/code-map.json`；
- Business Map：只消费经现有 checker 证明 current 的 `projections/CONTEXT.md`；
- Business Knowledge：只消费经现有 validator 证明可用的 `review/review-pack.json`。

## 不变量

- 只读项目内 real path，拒绝 symlink、越界路径和超大输入。
- 只向 stdout 输出一个 `wuyong-agent-context-pack/v1` JSON；不创建 task id、缓存、Map、
  `codex_context`、`codex_artifact` 或其他文件。
- 不调用 Map BUILD、PROJECT、refresh、render、research 或网络能力。
- 输出只含经敏感值过滤的 ID、短 label/locator/text、状态和 refs；raw evidence、完整 graph properties、
  完整 source/claim registry 与用户完整 instruction 不进入包。
- 每个 source 声明 `revision/digest/freshness/coverage`；
  `shown/total/truncated/truncation_reasons/zero_reason` 始终显式，并区分 confirmed absence、
  not indexed、stale、partial coverage、blind spot 与 truncation。missing、stale、partial 和 invalid
  不解释为“事实不存在”。
- token 预算约束实际 stdout compact JSON envelope，而不只是节点数量。Main 默认 1000，helper 默认 500。
- canonical CLI 是 `agent_context_source_adapter.py.source`：它绑定 `agent_context.py` 的逻辑源码摘要并
  只替换 Code Map 的多信号累计排序，Business Map 与 Business Knowledge 排序保持原样。`touched:`、
  `symbol:`、`module:`、`route:`、`intent:`、`acceptance:`、
  `dependency:` selector 有小幅确定性权重；重叠词组去重，依赖邻居仍由原查询实现扩展。
- Direct Execution 使用 stdout 即弃；Managed resume 也只能保存 selector、digest 和 pointer，不能
  复制包正文成为第二事实源。

## 使用

```bash
python3 wuyong-task-wizard/internal-runtime/agent-context/agent_context_source_adapter.py.source \
  --project-root . \
  --task "修复支付确认超时并补充对应测试" \
  --role main \
  --source auto \
  --format json
```

更窄的 helper 查询：

```bash
python3 wuyong-task-wizard/internal-runtime/agent-context/agent_context_source_adapter.py.source \
  --project-root . \
  --task "检查 PaymentService 的上游调用" \
  --role helper \
  --assignment-id assignment-payment-upstream \
  --agent-identity-ref /root/payment-reviewer \
  --selector touched:src/payment/service.py \
  --selector symbol:PaymentService \
  --source code-map \
  --format json
```

helper 必须提供 Host 分配的 `assignment_id`、`agent_identity_ref`、至少一个 assignment selector 和显式
source；helper 查询只用这些 selector，不从 Main instruction 扩张查询。包用 `selector_digest` 绑定实际
selector 集合。`--business-map-root` 和 `--business-knowledge-root` 只接受项目内路径。显式 source 只改变只读
选择，不授权创建缺失数据。CLI exit code 表示包是否安全生成；Map 缺失或陈旧进入 source status/gap，
普通任务仍可继续读取当前源码补证据。
