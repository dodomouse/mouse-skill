# Gotchas Ledger

Gotchas 是 lightweight regression memory。它记录团队或项目已经踩过、未来容易复犯、且有真实证据的旧坑。Gotcha 不是普通总结、偏好清单或灵感摘录。

## 进入条件

- 来自真实 mistake、user correction、rework、verification failure、policy violation、routing miss 或 repeated failure。
- 能写成可执行 avoidance_rule。
- 有 evidence_required，未来可以验证是否避免复犯。
- 不包含 secret、raw log、private transcript、cookie、token、password、private key 或敏感原文。

## 禁止进入

- 第一次正常澄清。
- 用户只是新增需求。
- 没有复犯风险的一次性环境问题。
- 未验证的外部文章观点。
- 为了显得“沉淀”而把 closeout summary 改写成 gotcha。

## 生命周期

- current-run gotcha: 当前任务中临时使用。
- project proposal: closeout 后建议进入项目规则或 context proposal。
- long-term proposal: 需要用户确认后才可进入长期 memory / KNOWLEDGE_ROOT proposal。
- superseded / archived: 规则过期、被更强规则替代或不再适用。

## Recall

任务启动、规划、执行、验证和 closeout 前只加载相关 gotchas。无关 gotchas 不应污染上下文。
