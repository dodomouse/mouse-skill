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
