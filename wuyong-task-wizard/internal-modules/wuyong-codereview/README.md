# wuyong-codereview

`wuyong-codereview` 是内部代码审查 skill，用于把普通 diff review 提升为资深开发级全局审查：先理解系统职责、调用链、状态链、数据链、资源链、可选 code-map 查询结果和知识库背景，再判断风险是否真实成立。

## 适用场景

- 对 local diff、branch diff、commit、PR 或用户提供的 diff 做全局代码审查。
- closeout / publish 前需要判断 findings 是否真的 actionable。
- 需要结合 `KNOWLEDGE_ROOT`、项目知识库、历史误报、业务规则和当前源码做交叉验证。
- 用户显式提供 code-map JSON / SQLite，需要把 query-node / impact / behavior 查询结果转为 `Code Map Review Context`。

## 不适用场景

- 没有 diff 或 review target，只做普通 code map。
- ??? GitHub ????????? GitHub ????????????????? GitHub cache hygiene skill?
- 需要直接修复代码；本 skill 只产出 advisory review 和知识贡献 proposal。
- 需要扫描真实项目或生成 `.code-map`；本 skill 只消费用户显式提供的 code-map。

## Lazy Load Contract

启动时只读取 `SKILL.md`。真正进入审查时再读取 `references/senior-global-code-review.md`，并只按需读取项目知识、源码、测试和上下游文件。不要在空白 wizard 启动时加载全部 review reference。

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/self-test.sh
powershell -ExecutionPolicy Bypass -File .\wuyong-codereview\scripts\self-test.ps1
python3 scripts/run_codereview_selftest.py
python3 scripts/run_codereview_code_map_integration_selftest.py
python3 wuyong-task-wizard/internal-modules/wuyong-codereview/scripts/codex_review.py --dry-run
```

`scripts/codex_review.py` 继承原 closeout helper 能力：选择 local / branch / commit review target，默认安全模式调用 advisory `codex review`，支持 `--dry-run`、`--json`、`--parallel-tests` 和显式 yolo gate。自检只验证 skill 包结构、触发硬约束、helper 目标选择和脚本语法；真实审查是否可完成仍取决于 review target、知识库可读性和项目验证命令。

## Code Map Review Context

V0.3 建立 `wuyong-code-map` 到 `wuyong-codereview` 的消费协议。`scripts/code_map_review_context.py` 只读取用户显式提供的 code-map JSON / SQLite，并调用 `wuyong-code-map/scripts/code_map.py` 的 `query-node`、`impact`、`behavior` 查询能力。

- code-map 是事实源和影响面输入，不是 finding 判定器。
- 缺少 code-map 时输出 `code_map_status = not_provided | unavailable`，review 降级但不阻塞。
- code-map 命中不能单独产生 `CONFIRMED` 或发布拦截结论，仍需当前源码、调用链、状态链、数据链、保护机制或测试证据。
- synthetic code map 只能用于 selftest，不能作为真实项目事实。
- 本集成不扫描真实项目、不实现 AST、不写真实项目 `.code-map`、不新增 task-wizard 公共入口。

## Task/Scope Compliance

`scripts/review_bundle.py` 从固定 review target 构造真实 Git Diff、文件前后 fingerprint
与 hunk hash，再调用 `scripts/task_scope_review.py`。`scripts/codex_review.py
--review-bundle-input` 是正式组合入口；helper 本身仍不调用 Git、网络、Codex 或
Scope Guard。

- 检查实际文件是否有 Acceptance mapping、是否被 Scope Guard 标记为
  `out_of_scope` / `blocked` / `scope_expansion_required`。
- 检查 Managed Slice `allowed_files` 与 live scope audit 的实际文件是否一致。
- 接受 `mapped | unmapped | out_of_scope | unknown` hunk semantic marker，以识别已授权
  文件内的顺手扩围。
- 保留 Dirty waiver 与 verification 改写范围的失败语义。
- 与 global review 固定按 `union_without_suppression` 合并；两类结论互不掩盖，
  Verification Gate 仍是唯一完成权威。
- 非空 task contract 仍须有 `primary_goal` 和至少一项完整 Acceptance；空数组或缺少
  `id` / `criterion` / `status` 时输出 `task_contract_incomplete` /
  `INCONCLUSIVE`。合同缺失或不完整时，即使存在实际 Changed Files，也不从不存在的
  Acceptance 产生确定性 mapping finding；独立 live Scope / Verification finding 可
  保留，但 task/scope 方向仍是 `inconclusive`。无明确 `reason` 和非空 `evidence` 的
  `not_applicable` 也保持 `INCONCLUSIVE`。
- v2 合同的 `in_scope/out_of_scope` 是业务语义；路径越界只由 Scope Guard 的
  `expected_write_paths`、`expected_write_roots`、`no_touch` 与真实 Diff 确认。v1
  输入继续只读兼容旧路径边界/glob。
- v2 中每项 `pass/met` Acceptance 必须绑定同一 Scope Session、当前
  `task_diff_sha256`、`verification_context_sha256`、`command_ids` 与 `evidence_ids`；
  调用方自报 `status: pass` 不构成证据。
- 每个 semantic hunk 必须绑定当前真实 Diff 的 hunk id、文件前后 fingerprint、
  `hunk_content_sha256` 和 review source。缺少实际文件的 semantic hunk 覆盖时，原本
  可通过的结论降为 `INCONCLUSIVE`。非空但结构不完整的 live Scope audit 同样不能
  支持 `compliant`；每个 file result 必须具有非空 `file` / `status` / `reason` /
  `acceptance_id`，使用 Scope Guard 的合法 status/reason 配对，且 PASS 路径逐行
  `in_scope`。空 `hunk_id`、空 `summary` 或未经路径授权的 `mapped` hunk 不计作
  semantic 覆盖；任一非 object 或错误类型 hunk 使结果保持 `INCONCLUSIVE`，空白字符串
  也不构成 `not_applicable` evidence。
- `combined_review` 显式保留 global 与 task/scope 两侧结论。任一侧失败时
  `final_status: fail`、`pass_eligible: false`；未提供 global review 时不生成虚假
  合并 PASS。

每条 finding 使用稳定 `finding_type`，覆盖 Acceptance 缺失/部分实现/实现相反、未请求
行为/重构/依赖/构建或配置变更、Changed File 无 Acceptance mapping 和
`out_of_scope_change`。同一个已授权文件中的额外 hunk 通过显式 `marker` / `tags`
识别；路径已授权不代表 hunk 语义属于任务。

机器输出遵循 `templates/task-scope-review.schema.json`。固定确定性 fixture 由
`python3 scripts/run_task_compliance_review_selftest.py` 验证。
