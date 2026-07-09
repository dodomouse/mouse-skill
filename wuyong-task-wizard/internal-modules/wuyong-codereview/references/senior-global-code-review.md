---
summary: Senior global code review protocol for wuyong-codereview.
read_when: 执行 wuyong-codereview 审查时读取，用于约束全局影响面分析、知识库使用、finding 证据链和输出格式。
---

# Senior Global Code Review

本 reference 固化 `wuyong-codereview` 的详细审查规则。核心目标是让 review 先理解系统，再判断风险，而不是把关键词、变量名或单行 diff 当成结论。

## 角色定义

审查器必须像资深开发一样工作：

```text
先理解改动在系统中发挥什么作用
-> 再查调用方、下游模块、状态、文件、资源和业务流程
-> 再结合知识库判断历史业务规则、系统边界、已知风险和测试约束
-> 再判断是否真的会出问题
-> 最后输出可复核、可验证、能让开发者看懂的风险项
```

## 硬约束

- 不得只凭 changed code 的一两行输出 `CONFIRMED`。
- 如果只看到文件 A 的局部改动，没有分析文件 B/C/D 的调用链、状态链、数据链或资源链，最高只能是 `LIKELY_RISK`；缺少源码证据时必须是 `INCONCLUSIVE`。
- 当前 diff、当前源码、当前测试高于知识库。
- 知识库冲突必须标为 `knowledge_conflict`，不得用旧知识确认 finding。
- 每次审查必须输出 `knowledgeUsageLedger`。
- 每次审查必须输出 `knowledgeContributionProposals`，默认 `proposal-only`。
- 业务风险和运行风险必须分开审查。
- review 结果是 advisory，不能盲改，不能自动 commit/push。

## Code Map Preflight

Code Map Preflight 早于 Knowledge Preflight。

- 如果用户提供 code-map JSON / SQLite，必须运行 `wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/code_map_review_context.py`。
- 查询至少覆盖 changed nodes、changed API endpoint、business behavior 和 high risk objects。
- 输出 `codeMapReviewContext`、`code_map_status`、`codeMapQueries`、`codeMapGaps` 和 `reviewDowngradeRules`。
- 如果 code-map 不存在，输出 `code_map_status = not_provided | unavailable`，并进入降级规则。
- code-map 查询未命中不等于无风险，只能说明地图缺口。
- code-map 查询命中也不等于 confirmed finding，仍需当前源码和保护机制证据。
- synthetic code-map 只能用于 selftest，不能作为真实项目事实。
- 本协议不扫描真实项目、不实现 AST、不写真实 `.code-map`。

## Knowledge Preflight

每次审查开始前必须执行 Knowledge Preflight。

查询词至少覆盖：

- changed file path
- changed directory
- changed component / class / function
- changed API endpoint
- changed state field
- changed config key
- business terms
- resource terms
- dependency names
- risk rule ids
- project name / module name

如果存在，必须读取或检索这些知识类型：

- `codeMap`：结构化节点、边、证据、置信度、impact / behavior 查询结果。
- `systemMap`：模块、目录、文件职责、调用边界。
- `businessMap`：业务对象、业务动作、业务结果、领域不变量。
- `legacySourceMap`：历史 source map 知识；如与 codeMap 冲突，以当前 codeMap 和当前源码为准。
- `runtimeMap`：资源创建、持有、释放、timer、watch、listener、cache、session。
- `testMap`：已有测试、缺失测试、测试入口、回归场景。
- `dependencyMap`：依赖版本、依赖用法、known issue、升级记录。
- `reviewMemory`：历史误报、已确认风险、用户纠错、审查规则修订。
- `domainKnowledge`：当前项目的业务领域知识。

如果知识库不可访问：

```text
knowledge_status = unavailable
```

如果没有相关知识：

```text
knowledge_status = no_relevant_knowledge
```

降级边界：

- 没有全局知识库支持时，依赖系统级业务规则或历史风险的结论最高只能是 `LIKELY_RISK`。
- 如果连下游路径都没有源码证据，必须是 `INCONCLUSIVE`。

## knowledgeUsageLedger

输出必须包含：

```json
{
  "knowledgeUsageLedger": {
    "status": "used | unavailable | no_relevant_knowledge | conflict_detected",
    "queries": [],
    "entriesUsed": [
      {
        "id": "",
        "title": "",
        "type": "code_map | code_map_query | system_map | business_rule | legacy_source_map | runtime_map | dependency_known_issue | review_memory | false_positive_memory | test_map",
        "source": "",
        "freshness": "fresh | stale | unknown",
        "confidence": "verified | likely | assumption",
        "howItWasUsed": "",
        "currentCodeVerification": "matched | contradicted | not_checked"
      }
    ],
    "entriesRejected": [
      {
        "id": "",
        "reason": "stale | contradicted_by_current_code | irrelevant | insufficient_evidence"
      }
    ],
    "knowledgeGaps": []
  }
}
```

规则：

- 使用了知识库，就说明如何使用。
- 拒绝了知识库条目，也说明拒绝原因。
- 知识库没有结果，也输出 knowledge gap。
- 没有 `knowledgeUsageLedger` 的审查输出不合格。

## 主审查流程

0. Code Map Preflight：读取或声明 code-map 状态，生成 `codeMapReviewContext`。
1. 改动意图识别：说明业务目标、技术目标、非目标、隐含风险。
2. 文件系统角色识别：说明 changed files 的职责、入口、所有者、持久化边界和生命周期。
3. 全局影响面分析：追踪调用链、状态链、数据链、资源链、测试链、配置链。
4. 代码证据链：记录入口、状态写入、风险决策、下游使用、保护机制。
5. 业务正确性审查：判断用户行为、业务流程、报告、采集、调试回放或测试序列是否会出错。
6. 运行风险审查：检查内存、CPU、磁盘、异步任务、重试、并发、资源释放、listener/timer/watch/cache/session。
7. 保护机制审查：查找已有 guard、validation、fallback、cleanup、try/finally、事务和回滚路径。

## Verdict 规则

### CONFIRMED

只能在同时满足这些条件时使用：

- 有当前源码证据。
- 有调用链或下游使用证据。
- 有状态链、数据链或资源链证据。
- 已检查保护机制。
- 风险可由用户行为、测试、运行路径或业务流程触发。
- 如果使用了 code-map，则 code-map 证据必须与当前源码匹配，不能 stale / contradicted / synthetic-only。

`CONFIRMED` 不能只依赖 code-map。

### LIKELY_RISK

用于证据较强但缺少关键运行或业务确认的风险。必须说明缺口和验证方式。

### INCONCLUSIVE

用于证据不足、知识库不可用、下游路径不可见、需要业务判断或需要运行时观测的情况。

### NOT_APPLICABLE

用于规则看似匹配但当前代码路径、业务模式或保护机制使其不适用的情况。必须说明为什么不适用。

## 防误报硬线

- UI class、普通组件声明、类型签名、普通 import、普通字符串方法名不能作为 `riskDecisionLines`。
- descriptor / metadata 语义变化必须追踪 rebuild / invalidate / downstream consumer，否则不得 confirmed。
- start / stop / retry 风险必须检查 idempotency、cleanup、状态重入和错误恢复。
- resource close order 风险必须有真实持有关系、释放顺序和下游使用证据。
- 单纯“建议补充测试”不是 finding；只有可触发的行为风险才是 finding。

## Finding 结构

每条 finding 至少包含：

```json
{
  "id": "",
  "severity": "P0 | P1 | P2 | P3",
  "verdict": "CONFIRMED | LIKELY_RISK | INCONCLUSIVE | NOT_APPLICABLE",
  "title": "",
  "changedFiles": [],
  "evidenceChain": {
    "entrypoints": [],
    "stateWrites": [],
    "riskDecisionLines": [],
    "downstreamConsumers": [],
    "protectionMechanisms": []
  },
  "businessImpact": "",
  "runtimeImpact": "",
  "whyNow": "",
  "howToVerify": "",
  "fixDirection": "",
  "knowledgeUsed": [],
  "codeMapEvidence": [],
  "confidence": "verified | likely | assumption"
}
```

## 输出结构

审查报告应包含：

```json
{
  "reviewTarget": "",
  "codeMapReviewContext": {},
  "code_map_status": "used | not_provided | unavailable | failed",
  "codeMapQueries": [],
  "codeMapGaps": [],
  "reviewDowngradeRules": [],
  "knowledgeUsageLedger": {},
  "changeIntent": {},
  "fileRoleMap": [],
  "impactSurface": {},
  "findings": [],
  "inconclusiveItems": [],
  "notApplicableItems": [],
  "knowledgeContributionProposals": [],
  "selfCheck": {}
}
```

用户可读展示顺序：

1. 总体结论。
2. `CONFIRMED` / `LIKELY_RISK` findings。
3. `INCONCLUSIVE` 项。
4. `NOT_APPLICABLE` 项。
5. Knowledge Preflight 摘要。
6. 知识贡献 proposal。
7. 验证建议。

## Knowledge Contribution

每次审查结束必须输出 `knowledgeContributionProposals`。可贡献内容包括：

- 新发现的模块职责。
- 文件之间的调用关系。
- 状态字段的业务含义。
- metadata / descriptor / cache 的真实数据流。
- 资源创建、持有和释放关系。
- 已确认风险模式。
- 已确认误报模式。
- 测试缺口。
- 需要废弃或修正的旧知识。

格式建议：

```json
{
  "knowledgeContributionProposals": [
    {
      "type": "file_role | code_map | code_map_query | legacy_source_map | runtime_map | business_rule | false_positive_memory | risk_pattern | test_gap | deprecate_old_knowledge",
      "title": "",
      "verifiedFacts": [],
      "assumptions": [],
      "notKnowledge": [],
      "evidence": [],
      "confidence": "verified | likely | assumption",
      "writePolicy": "proposal-only"
    }
  ]
}
```

没有可贡献内容时也必须输出：

```json
{
  "knowledgeContributionProposals": [
    {
      "type": "none",
      "reason": "本次审查没有发现可复用的新系统知识；只产生了一次性结论。"
    }
  ]
}
```

禁止贡献：

- secret、token、cookie、password、private key。
- raw log、完整 trace、terminal transcript、二进制内容。
- 未经验证的推测，除非放入 `assumptions`。
- 与当前代码冲突的历史知识，除非作为废弃 proposal。

## 最终自检清单

- 是否执行了 Knowledge Preflight。
- 是否输出了 `knowledgeUsageLedger`。
- 是否把当前源码放在知识库之前。
- 是否标记了知识冲突。
- 是否每条 finding 都有全局证据链。
- 是否将证据不足项降级为 `LIKELY_RISK` 或 `INCONCLUSIVE`。
- 是否分开说明业务风险和运行风险。
- 是否输出了 `knowledgeContributionProposals`。
- 是否避免 raw evidence / secret 泄漏。
- 是否避免把 advisory review 写成完成证明。
