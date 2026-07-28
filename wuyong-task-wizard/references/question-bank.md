# Question Bank

本文件只为真正缺失且会影响正确性或风险边界的信息提供最小问题模板。Task Wizard 不显示固定菜单；普通实现细节由 Codex 按仓库约定选择并继续执行。

```yaml
default_user_interactions: 0
max_user_interactions_per_task: 10
evidence_first: true
dominant_safe_option: auto_resolve
```

交互次数只统计实际输出给用户的阻断性问题，与 Managed Workflow
`max_iterations` 无关。计划、状态更新、说明和最终报告均不计数。

## 提问前的五项判定

仅当以下条件同时满足时才允许提问：

1. 代码、测试、配置、文档、版本历史、代码地图、业务知识和运行证据均不能可靠给出答案；
2. 不同答案会改变业务结果、目标、Acceptance、范围、不可逆风险、仓库外/生产/凭据/Git 发布授权之一；
3. 没有安全、可逆、符合仓库约定且明显占优的默认项；
4. 模型不能依据现有工程约定自行决定；
5. 没有答案很可能实现错误，或高风险操作必须停止。

提出问题前由 Decision Gate 记录 `facts_checked`、证据不足、只能由用户决定、各选项影响、
推荐答案，以及推荐答案不能自动采用的理由。任一证据字段缺失时拒绝发问。

## 不需要提问

用户已经用 `修改|修复|实现|开发|重构|优化|更新|删除冗余代码|补充测试|改造` 描述当前仓库任务时，不再询问：

- 是否允许读取或分析代码；
- 是否批准普通设计方案；
- 是否允许修改任务范围内的源文件或测试；
- 是否允许运行本地 format、lint、typecheck、build 或测试；
- 是否先批准计划或创建设计文档；
- 是否创建任务编号、CONTEXT_ROOT 或 ARTIFACT_ROOT；
- 是否继续下一阶段。

创建新分支属于不可询问红线。任何问题模板、选项、推荐、状态说明或安全替代都不得明示、
暗示、建议、咨询是否创建新分支，也不得询问新分支名称。只有用户当前指令已显式要求创建
时才可执行；否则留在当前分支，分支依赖动作无法继续时直接报告 `blocked`。创建 PR
永久 `block`，不得询问授权、建议 PR 流程，或把 PR 请求转化为新分支问题。

普通实现方式、类/函数/变量命名、现有模块内文件位置、仓库已采用的框架或工具、测试
位置、是否运行本地验证、是否采用 TDD，以及多个不改变业务结果的可逆技术方案均不提问。
采用仓库现有约定、兼容性不低且变更最小的明显占优方案，并在最终结果中记录重要取舍。
代码整洁、警告、技术债和相邻问题只报告，不消费交互次数。

## 可以提问的边界

只有缺失信息会造成高风险或实质影响正确性时，提出一个最小问题：

- 无法确认目标仓库；
- 仓库根之外写入或系统级配置；
- 凭据、token、密码或 secret；
- 生产环境操作；
- 不可逆数据库迁移或大规模用户数据删除；
- 付费或可能产生明显费用的外部服务；
- 无法通过技术判断消解的业务冲突；
- 用户未授权的 commit、push 或 publish；
- 明显超出原始任务范围的破坏性修改。

force push 和创建 PR 始终 block，不提供确认绕过。

如果有推荐答案但不同选择仍对应不同业务结果、范围或风险，可以推荐但仍须询问。一次
交互只包含一个决策维度，不把多个无关问题合并。用户明确授权后将 Decision 标记为
`resolved`；同一 `dedupe_key` 的未解决问题不得重复计数，已解决问题不得换一种说法重问。
计数必须来自宿主签发 `task_interaction_id` 与仓库身份对应的唯一 active Session；
调用方整数、漏传 Session ID 或更换临时目录均不改变真实计数。最终报告或明确取消时关闭
Session，关闭/过期 Session 不再接收问题。
第 10 次问题可正常提出；准备提出第 11 次时停止并返回：

```yaml
status: blocked
reason: user_interaction_limit_reached
```

最终报告列出未解决的关键决定和已能完成的部分，不展示内部 Decision Session JSON。

## 最小问题模板

### 目标仓库不确定

```text
我无法可靠确认要修改的仓库。请提供目标路径；确认后使用该仓库当前分支。
```

### 高风险外部写入

```text
这一步会写入当前仓库之外的 <target>，不在原始工程授权内。是否授权该具体写入？
```

### 生产或不可逆操作

```text
这一步会影响 <production/data>，且可能不可逆。请确认执行边界、回滚方案和授权人；确认前停止该操作。
```

### 业务冲突

```text
需求 A 与需求 B 在 <conflict> 上不能同时满足，技术上无法代替业务取舍。请确认以哪一项为准。
```

### 发布动作未授权

```text
实现和验证可以继续，但 commit/push/publish 尚未获得授权。是否执行 <specific action>？
```

用户原始指令已明确“提交并 push”时，不使用最后一个模板重复确认；仍执行 Verification、变更范围和 Publish Package Gate，且禁止 force push。

## Managed Workflow / Resume 补充

显式 workflow、bounded loop、六位任务号 resume 或 takeover 先读取现有状态并尝试确定恢复身份、冲突状态或 lease 所有权。证据足以确定且继续执行仍在授权边界内时直接继续；只有真实冲突无法消解、lease 所有权不明或风险边界需要新授权时才提出一个最小问题。普通 Direct Execution 不询问 task number、CONTEXT_ROOT、ARTIFACT_ROOT、完整 Slice Contract 或 workflow admission。

## 输出约束

普通任务只输出结果、主要修改、验证结果和必要的剩余风险。只有 `needs_user_decision|block` 才把 Policy Decision 暴露给用户；不要倾倒内部 gate YAML。
