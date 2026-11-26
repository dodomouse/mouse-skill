---
name: wuyong-business-map
description: 业务知识治理：建设、维护、晋升和投影可追溯的项目 Business Map。
---

# wuyong-business-map

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

## Authority

本 Skill 是项目 Business Map 的唯一 canonical write/admission owner。强模型负责理解资料、提取
Candidate、发现实体/关系/冲突并撰写 Knowledge Page；确定性脚本负责 source identity、claim
provenance、stable ID、ontology/identity/conflict boundary、freshness、state transition、projection、
validation 与 generated ownership。

Business Map 的事实源是 Source、Claim、Ontology、Entity、Relationship 与 Gap。Candidate Pack
只是 admission input；CONTEXT、Knowledge Page、index、review pack 和 graph view 都是可重建
projection，不得反向成为事实源。

## Knowledge Lifecycle

本 Skill 有四种 operation，不是四个 Skill：

- `BUILD`：用户明确要求建立知识库时，从空目录 bootstrap，接收强模型产出的 Candidate Pack，
  admission 后构建 graph、pages/index、CONTEXT 并验证。不得用未来任务的渐进积累替代显式建设。
- `MAINTAIN`：source 或 canonical facts 变化时，只传播 changed/stale/review_required 的依赖链，
  不例行推倒全库。
- `PROMOTE`：任务观察、用户输入、Code Map、runtime 或 Business Knowledge 研究形成 Candidate Pack，
  再由唯一 admission owner 决定 `ADMIT|SUPERSEDE|CONFLICT|REVIEW_REQUIRED|REJECT`。
- `PROJECT`：从当前 canonical map 复算 lightweight CONTEXT、Knowledge Page manifest 和 indexes；
  stale projection 不得冒充当前事实。

除显式 BUILD 外，Wizard development write task 在 code freeze 后可从 evidence 提取 material Candidate 并经
`PROMOTE` admission；缺图只做 lightweight partial bootstrap（不等同 BUILD），无 material candidate 是正常 no-op。

统一入口：

```bash
python3 wuyong-business-map/scripts/business_map.py status --kb-root .business-map --format json
python3 wuyong-business-map/scripts/business_map.py build --repository-root . --candidate-pack candidate.json --format json
python3 wuyong-business-map/scripts/business_map.py maintain --kb-root .business-map --source-state source-state.json --format json
python3 wuyong-business-map/scripts/business_map.py promote --kb-root .business-map --candidate-pack candidate.json --format json
python3 wuyong-business-map/scripts/business_map.py project --kb-root .business-map --format json
python3 wuyong-business-map/scripts/business_map.py validate --kb-root .business-map --format json
```

## Admission boundary

Candidate 依次经过 Source validation、Claim validation、Identity resolution、Ontology mapping、
deduplication、conflict detection 和 evidence qualification。禁止 last-write-wins、按 recency 静默
覆盖、用模型 confidence 升级 reviewed、用相同 label 自动 same_as。

只有 source 合法、claim evidence closure 完整、identity 唯一、ontology 明确、无 conflict/权限或
material ambiguity，且不覆盖 contradictory reviewed truth 时可以 safe promotion。证据不足、模型
推断、static code 声称 runtime/business truth、partial source、外部 claim 未复核或 identity 冲突时
保存 Candidate/Gap/Conflict 并标 `REVIEW_REQUIRED`，默认不打断用户；只有真正业务决策才询问。

用户在当前对话明确提供的事实可以成为 `source_type: user_input`、`fetch_status: manual_input` 的
manual source；不得伪造 official 来源，高影响规格可保留 verification gap。Code Map 只提供
implementation/static candidate evidence，不能证明业务应该如此或 runtime 确实如此。

`wuyong-business-knowledge` 始终 `business_map_access: read_only`。其 external research proposal
必须转换成 Candidate Pack，再回到本 Skill admission；它不能直接修改 Business Map。

## Repository and evidence boundary

用户明确初始化、生成、更新或维护时，当前任务授权项目内必要扫描与写入。root 依次取用户路径、
唯一现有 config/manifest、默认 `.business-map`；只有多个同可信 root 会产生不同结果时才询问。
bootstrap 只创建空 schema，不虚构 source、claim、entity 或 relation。

默认可检索用户业务域的公开资料；用户的 offline/domain 边界优先。外部项目只进入 source
metadata、短 claim 与 adoption proposal；不得 vendor 第三方源码、长正文、prompt、dashboard、
plugin metadata、私有格式或受限内容。public 输出不得引用 internal_only、restricted、failed 或
未授权 source。raw log、PDF 原文、截图、trace 和大 JSON 进入 artifact，不进入长期 narrative。

仓库外未指定路径、`no_touch`、secret、publish 和高风险外部动作仍服从 Wizard Policy；
commit/push/publish 必须有当前用户明确授权。

## Deterministic invariants

- 每个 canonical claim 都有合法 source closure；partial/unavailable/stale source 传播为 refresh/review。
- 冲突 claim 只能进入 Conflict/Important Ambiguity，不能支撑 Core Entity/Relationship/definition。
- canonical identity、alias、same_as、temporal interval 与 identity conflict 保留 evidence；重名不合并。
- Knowledge Page 的 manifest 必须闭合 claim/source/entity/relation/gap refs；正文不能产生新事实。
- CONTEXT short definition 长度有界且只能引用 reviewed、current、non-conflict、non-static claim。
- graph、CONTEXT、page/index 保存 source digest；源变化使依赖 projection stale。
- `pass|partial|blocked|unverified|failed` 只来自实际 validator/oracle，不来自模型声明。

## Conditional references

分支规则只有在对应条件成立时，才按 `../registry/context-pointers.json` 中本 Skill 的
`load_when` 选择单个 reference；该 manifest 是 canonical pointer，不得启动时 read-all。

`wuyong-code-map` 提供代码结构候选，Business Knowledge 提供 external evidence candidate；本 Skill
不复制其 authority。版本与架构叙事见根 README 和生成的 architecture projections。
