# Development Knowledge Accumulation

本 reference 只在 Wizard 任务的最终 actual diff 表明发生 development write，或需要收尾 knowledge
sync 时加载。它定义任务收尾合同，不创建新的 Skill、Module、runtime ledger 或 knowledge store。

## 1. Task classification

`development_write_task` 由 task semantics 与最终 workspace actual diff 共同决定。源代码、测试、schema/protocol/API、
运行行为配置、build/deployment/packaging、migration、前后端、firmware/native/SDK 或架构行为变化属于
development write。纯 README 拼写、排版、翻译、研究、问答、readonly review，以及用户明确禁止修改
knowledge artifacts 的任务不自动积累。开始时不要仅凭 prompt 武断排除；以最终 actual diff 为事实。

用户明确的 `no_touch`、readonly 或 freeze 优先于自动积累。Map generated changes 是项目内
`required_support`/`generated knowledge support`，仍须通过 workspace boundary 和 final Scope Audit；
Map sync 不得修改产品源代码。

## 2. Freeze-after-implementation lifecycle

对 development write task，主 Wizard 串行执行：

```text
implementation → targeted/full verification → code freeze → final workspace actual diff
→ Code Map touched-scope sync → materiality assessment → Candidate Pack
→ Business Map bootstrap-if-missing → PROMOTE → PROJECT-if-canonical-changed
→ map validators/freshness → final Scope Audit → report
```

Subagent/worker 只能输出 observations、candidate facts 和 evidence links；不得并发写 `.code-map` 或
`.business-map`。Map 自身 validator、projection 和 generated output 不触发产品测试全量重跑。

## 3. Code Map contract

- Existing valid `.code-map`：以 Scope baseline→final actual diff 为输入，只处理 added/modified/deleted/
  renamed files 和确定性直接依赖，优先调用 `project_scan_plan`、`code_map_update`、`diff_overlay`、
  `diff_node_candidates` 与 freshness gate。
- Missing `.code-map`：只建立 touched-scope partial seed，记录
  `coverage_mode: incremental`、`coverage_status: partial`、`full_build_completed: false`。不可把 seed
  报告成 full BUILD。
- Automatic accumulation never runs a full repository scan, full Business Map BUILD、历史 source refresh 或
  external research。只有用户显式要求 full BUILD、Map 损坏且无法安全增量恢复，或 deterministic validator
  证明增量不可恢复时，才可建议 full operation；高成本 full scan 只能返回 `partial/stale` 并建议显式 BUILD。
- `code_map_sync_status` 是 `pass|partial|blocked|unverified|waived_by_user`；sync failure 不得静默。

## 4. Material Knowledge and Business Map admission

每个 development write task 都执行一次 Material Knowledge Assessment，但 no-material 是成功 no-op。
只提取 durable、跨任务可复用、具有稳定 scope 且有 evidence closure 的业务概念、实体/关系、能力、规则、
约束、rationale、compatibility、workflow、I/O contract、failure mode、edge case、acceptance、术语和真实
runtime/hardware behavior。临时实现细节、开发日志和一分钟内可由 grep 完整恢复的事实不进入 material claim。

Evidence 类型必须准确：

- 用户明确项目事实：`source_type: user_input`、`fetch_status: manual_input`；不能伪装 official。
- Code Map/source：`origin: code_map`，只支持 implementation/static observation。
- 真正运行过的测试/runtime：`runtime_verified`。
- 真正设备证据：`hardware_verified`。
- 项目文档：按实际来源登记。

Static code 不得自动升级为 business truth。证据不足、推断、冲突、identity/ontology 不确定或 failed attempt
只能留在 Candidate/Gap/Conflict 并标记 `REVIEW_REQUIRED`，不能 ADMIT。Candidate 仍必须通过现有唯一
Business Map admission owner 的 source validation、claim validation、identity、ontology、dedup、conflict、
evidence closure、transaction 和 writer lock。重复规则复用现有 semantic dedup/canonical claim，不新增记忆层。

`.business-map` 缺失时可调用现有 lightweight bootstrap；bootstrap 只创建空 schema/config/structure，记录
`structure_initialized: true`、`knowledge_status: partial`、`build_mode: incremental_accumulation`、
`explicit_full_build: false`，随后 Candidate 必须走现有 `PROMOTE`。Canonical Business Map 变化才执行
`PROJECT`；没有变化不重建 CONTEXT。

## 5. Business Knowledge boundary

Business Knowledge 永远保持 `business_map_access: read_only`，不能直接写 Business Map。普通开发任务默认
`external_business_research: conditional_only`、`no-network`：只有当前任务确实因标准、协议、行业方法、官方
文档、互操作或业务正确性证据不足而无法正确设计/验证时，才进入 external research → adoption proposal →
Candidate Pack → Business Map PROMOTE。Bugfix、覆盖率不足或为了完善知识库本身，不构成研究触发条件。

## 6. Status and report

最终至少报告：

```yaml
implementation_status: pass|partial|blocked|unverified
verification_status: pass|partial|blocked|unverified
code_map_sync_status: pass|partial|blocked|unverified|waived_by_user
business_map_sync_status: pass|partial|blocked|unverified|waived_by_user|no_material_candidate
overall_status: pass|partial|blocked|unverified|waived_by_user
```

实现与验证通过但内部 Map validator/sync 失败时，`overall_status: partial`。用户明确 no_touch/readonly
禁止写 Map 时，Map status 为 `waived_by_user`，不得与内部失败混淆。失败或 partial 开发不得把尝试升级为
canonical truth；Code Map 只反映最终真实 workspace 状态。
