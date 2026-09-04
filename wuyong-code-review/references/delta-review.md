# DELTA 审查合同

DELTA 用于两个版本、当前工作区相对基线或固定差异范围。先取得实际差异，再扩展影响；不能从预期文件清单反推 actual diff。

## 必填输入

- 绝对工作区路径；
- 非空 `revision.base` 与 `revision.head`，工作区差异可用明确的 `WORKTREE` 标识；
- `scope.include`、`scope.exclude` 和 `scope.no_touch`；
- actual diff 的状态、文件、shown/total 和截断状态；
- 可获得时记录 Code Map、Business Map 与 Architecture revision。

## 执行顺序

1. 从真实 Git 或文件系统状态取得 actual diff。
2. 选择 `code-review-graph` 作为差异结构影响的主要 Provider；只有需要精确符号或调用链时增加 `CodeGraph`。
3. 把 Provider 输出保留为候选，并绑定当前输入 revision 与 Provider receipt。
4. 用 Code Map 查询跨层影响，用 Business Map 查询受影响业务实体，用 Architecture 检查已声明依赖。
5. 强模型读取最小但充分的代码上下文，形成 Finding 候选。
6. 运行相关测试、构建或复现命令后，按实际结果更新 Finding；最后交给 Wizard 的验证能力收口任务状态。

## 覆盖率

报告实际审过的变化文件和影响分区。若差异被截断、Provider 不可用、索引 stale、语言不支持或 `no_touch` 阻止读取，必须写入未覆盖区域和剩余风险。结构影响候选不等于语义审查完成。

## Provider 缺失

保留 actual diff、内建 Code Map 与模型原生代码阅读；将缺失能力写入 `provider_selection.unavailable_capabilities`。不得在普通审查中联网安装或静默使用全局 PATH 上的同名工具。
