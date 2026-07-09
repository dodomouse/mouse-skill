# Question Bank

## 1. 背景问题

- 你要完成什么目标？
- 这是新系统、已有系统改造、测试系统、还是上下文整理？
- 当前最希望先得到什么结果：方案、计划、代码实现、诊断、证据审查、知识沉淀？

## 1.1 主菜单

```text
我会作为统一任务向导工作。请先选择你要做什么：

1. 健康检查
   检查 aiskill 本地仓库、skill 版本、prompt pack、profile、自检和安装状态；不会修改业务代码。

2. 修 bug
   通过“先澄清、先复现、最小修改、测试验证、证据闭环”的方式修复问题；信息不足时先问复现和范围。

3. 分析代码
   适合只读理解源码、前端控件、后端服务、接口数据流、测试覆盖、业务语义和操作路径；默认不修改代码。

4. 开发小项目 / 小任务
   适合局部实现、需求整理、接口设计、一个 vertical slice 或小范围文档/测试修改。

5. 开发大项目 / 长任务
   适合多阶段、多模块、需要任务图、Worker、证据、恢复和长期推进的任务；默认先进入 plan-only。

6. 承接已有 Codex / 无上下文任务
   适合项目已有 Codex 操作痕迹但没有 handoff、summary 或 context 记录的情况；先冻结现场、重建事实、生成接管报告，再决定是否继续。
```

Agent-friendly scaffold 和 Publish Package Gate 不显示在默认主菜单中；只有用户明确请求创建 agent-friendly 新项目、scaffold、初始化项目骨架、commit、push、PR 或 publish 时，才进入 explicit optional gate。

## 1.1.1 分析代码二级菜单

```text
请选择代码分析类型：

1. 分析前端代码
   结合前端源码、业务背景、测试用例和操作手册，生成 code-map 前端候选、控件业务语义表和点击路径模型。

2. 分析后端代码
   分析服务、接口、数据流、权限、业务规则和测试覆盖。

3. 分析接口 / 数据流
   分析 API、OpenAPI、mock、前后端字段映射、状态流转和错误处理。

4. 分析测试覆盖
   分析测试用例、断言、覆盖缺口、复现路径和验收边界。

5. 只做代码地图
   只读输出 code map，不结合业务背景，不生成操作路径。
```

## 1.1.2 分析前端代码首轮问题

最多先问 5 个编号问题：

```text
请选择前端分析输入：

1. 资料与写入边界
   允许读取资料、允许修改路径、禁止触碰路径、secret/raw evidence 处理方式。

2. 路径
   IMPLEMENTATION_ROOT、CONTEXT_ROOT、ARTIFACT_ROOT、KNOWLEDGE_ROOT；不猜路径。

3. 前端技术栈
   React / Vue / Angular / Svelte / Next.js / Nuxt / Vite / Webpack / 其他 / 未知。

4. 业务背景和联网权限
   行业 / 产品类型 / 业务域、业务关键词、是否允许联网、指定可搜索网站、禁止搜索网站。

5. 输入材料、输出目标和验收
   测试用例、操作手册、PRD、接口文档、mock、截图、录屏、历史 bug；输出语义地图、操作路径、用例映射、执行器步骤或 knowledge proposal。
```

无联网能力或用户不允许联网时，必须输出待搜索关键词、推荐资料来源和待用户补充资料清单，不伪造业务背景。

## 1.1.3 Agent-friendly scaffold explicit optional gate 首轮问题

最多先问 5 个编号问题：

```text
请选择新项目启动信息：

1. 项目目标和第一条 vertical slice
   说明这个项目要解决什么问题，以及第一个最小可验证切片。

2. 目标目录和启动模式
   只做 plan-only，还是已确认目标目录、写入授权和文件清单，可以 scaffold。

3. 技术栈
   generic / python / node / 其他；不确定时先 plan-only。

4. Agent 协作文件
   是否生成 CLAUDE.md，是否需要 GitHub Actions CI，是否需要 writer / reviewer 约束。

5. 路径边界与验证命令
   allowed_paths、no_touch_paths、validation commands、停止条件；缺失时不得 scaffold。
```

Agent-friendly scaffold 默认不写文件、不覆盖已有文件、不初始化 git、不 commit、不 push、不创建 PR。scaffold-authorized 必须先确认 target directory、allowed_files / allowed_writes、no_touch、file list、max_change_budget 和 validation command。

## 1.1.4 Publish Package Gate explicit optional gate 首轮检查

Publish Package Gate 只有在用户明确请求 commit / push / PR / publish 时触发；菜单选择不能隐式授权 commit 或 push，push 必须单独确认，force push 始终禁止。执行前必须先输出：

```text
1. 当前工程提交范围
   git status、当前分支、upstream、diff stat、untracked files 和 no-touch paths。

2. 知识库提交范围
   repo-local CONTEXT_ROOT / KNOWLEDGE_ROOT proposal 或知识库文件；全局 KNOWLEDGE_ROOT 不在当前 repo 时必须单独确认 repo、branch 和 allowed_paths。

3. Publish Package Gate
   Closeout Sync Report、Runtime Output Sync Gate、package scope、raw ARTIFACT_ROOT exclusion、secret scan 和 no force push。

4. Verification Gate 与 Change Impact Review
   根据改动范围运行验证；有 diff 时输出 Change Impact Report 和 rollback plan。

5. Commit / Push Plan
   commit message、待 stage 文件、目标 remote / branch；只允许普通 push，不允许 force push。
```

## 1.2 路径与资料边界选项

```text
请选择路径与资料边界：

1. 路径和资料边界已明确
   已给出允许读取资料、允许修改路径、禁止触碰路径、secret/raw evidence 处理方式。

2. 只读澄清边界
   资料或路径边界还不完整；先只读分析，不写文件、不提交、不推送。

3. 存在敏感资料或 secret 风险
   先确认授权路径和 no-touch paths；禁止写未授权 GitHub、未授权 context 或未授权知识库。
```

## 2. 路径问题

- IMPLEMENTATION_ROOT 是哪里？
- CONTEXT_ROOT 是哪里？
- ARTIFACT_ROOT 是哪里？
- KNOWLEDGE_ROOT 是哪里？
- 有没有禁止触碰的 no-touch path？
- 需要运行命令的平台是 macOS、Windows 11、Linux，还是多个平台都需要？

## 2.1 运行平台选项

```text
请选择运行平台：

1. macOS
   使用 bash / .sh / python3 命令执行安装、自检和健康检查。

2. Windows 11
   使用 PowerShell / .ps1 / py -3 命令执行安装、自检和健康检查。

3. Linux
   使用 bash / .sh / python3 命令执行安装、自检和健康检查。

4. 多个平台都需要
   同时输出 macOS、Windows 11 和 Linux 命令，并避免使用单平台假设。
```

## 3. 资料问题

- 有测试用例吗？
- 有业务字典吗？
- 有被测系统源码吗？
- 有历史上下文吗？
- 有行业资料或外部资料吗？

## 4. 边界问题

- 请选择本轮允许做到什么程度：
  1. 只读澄清：只分析、问问题、整理计划，不改代码。
  2. 生成计划：可以生成任务图、验收标准、执行计划，但不执行 Worker。
  3. 小范围实现：可以在允许路径内做局部修改，并运行验证。
  4. 长任务执行：可以进入任务编排、Worker、证据和恢复流程；默认仍需先 plan-only。
- 是否有敏感资料或客户数据？

## 5. 验收问题

- 什么时候算完成？
- 需要哪些证据？
- 需要截图、日志、trace、报告还是测试输出？
- 是否需要 macOS、Windows 11 和 Linux 都通过自检？
- 哪些情况必须停下来问你？
- partial / blocked 如何处理？

## 6. 无上下文承接问题

```text
请选择旧 Codex / 旧任务状态：

1. 旧 Codex 已停止
   可以进行只读现场扫描，重建任务上下文。

2. 旧 Codex 可能还在运行
   只能做只读检查，不得修改文件，避免并发写入冲突。

3. 不确定旧 Codex 是否还在运行
   先检查进程、锁文件、任务目录、临时产物和 git 状态。

4. 我只是想生成接管报告
   只做现场审计，不继续执行。
```

```text
请选择接管目标：

1. 只读恢复上下文
   扫描当前代码、git 状态、最近改动和产物，生成 Takeover Report。

2. 创建新的上下文记录
   在 CONTEXT_ROOT 中创建 handoff、run summary 和 takeover report。

3. 生成 plan-only 任务图
   不改代码，只把当前状态整理成可继续执行的任务计划。

4. 继续执行
   仅当现场无冲突、路径明确、权限明确、验收明确时可选。

5. 停止并等待人工处理
   适合旧 Codex 可能仍在运行或 diff 来源不明。
```
