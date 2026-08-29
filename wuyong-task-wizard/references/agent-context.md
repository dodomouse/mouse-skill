# Task-scoped Agent Map Context

仅当 route result 的 `agent_context_plan.enabled=true` 时读取本 reference。它不激活三个 Map Skill，
只调用 `internal-runtime/agent-context/agent_context_source_adapter.py.source` 对既有投影做当前任务的
只读、有界查询。该入口绑定受保护实现的逻辑源码摘要，只替换 Code Map 候选排序计算；路径安全、投影读取、
freshness、coverage、预算、诚实零命中和输出仍由原实现负责。

当前没有隐式 Host consumer；route 的 `agent_context_plan.consumer=wizard-host-explicit-invocation` 是注入点，
Wizard/Host 必须显式执行 entrypoint 并消费 stdout。调用方把当前 project root、任务语义和已知
path/symbol/entity/topic 作为 selector 传入。Main 默认 1000 tokens；helper 必须绑定 Host 给出的
`assignment_id`、`agent_identity_ref`、显式 source 和自己的 assignment selector，查询只使用该 selector，
并由 `selector_digest` 对账，不能广播 Main 的完整包。包注入后，
Agent 必须保留 source authority、freshness、coverage、gap、blind spot 和 truncation；陈旧、partial、
零命中或被截断结果不能解释为无影响或不存在。

Selector 可以使用短前缀表达独立信号：`touched:`、`symbol:`、`module:`、`route:`、`intent:`、
`acceptance:` 与 `dependency:`。排序累计不同信号，但重叠词组只计一次，避免中文 n-gram 或重复
selector 放大分数；依赖邻居仍由原图查询逻辑扩展。不要把完整用户指令或长验收文案复制进 selector。

Code Map 是 implementation/static evidence，Business Map 是项目业务事实 owner，Business Knowledge
Review Pack 是外部领域复核投影。raw evidence 仍按 pointer 取用，不进入上下文包。缺失上下文不阻断
普通 Direct Execution，Agent 回退到 targeted source read；不得为了补上下文自动 BUILD、refresh、
PROJECT、render、research 或联网。

该调用本身是 stdout-only 的 Direct read，不创建 task id、Map cache、Managed snapshot、workflow state
或第二事实源；当前 Wizard 激活仍复用独立 Session Store 已创建的 bounded archive，但 Agent Map Context
不会额外创建或提升该 archive 的恢复权限。Managed snapshot 最多保存 query selector、source digest 和 pointer；恢复时
重新校验 freshness 后再查询。
