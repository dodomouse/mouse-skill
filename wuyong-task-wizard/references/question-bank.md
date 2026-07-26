# Question Bank

本文件只为真正缺失且会影响正确性或风险边界的信息提供最小问题模板。Task Wizard 不显示固定菜单；普通实现细节由 Codex 按仓库约定选择并继续执行。

## 不需要提问

用户已经用 `修改|修复|实现|开发|重构|优化|更新|删除冗余代码|补充测试|改造` 描述当前仓库任务时，不再询问：

- 是否允许读取或分析代码；
- 是否批准普通设计方案；
- 是否允许修改任务范围内的源文件或测试；
- 是否允许运行本地 format、lint、typecheck、build 或测试；
- 是否先批准计划或创建设计文档；
- 是否创建任务编号、CONTEXT_ROOT 或 ARTIFACT_ROOT；
- 是否继续下一阶段。

多个合理实现不构成提问理由。采用仓库现有约定、兼容性最好且变更最小的实现，并在最终结果中记录重要假设。

## 可以提问的边界

只有缺失信息会造成高风险或实质影响正确性时，提出一个最小问题：

- 无法确认目标仓库或目标分支；
- 仓库根之外写入或系统级配置；
- 凭据、token、密码或 secret；
- 生产环境操作；
- 不可逆数据库迁移或大规模用户数据删除；
- 付费或可能产生明显费用的外部服务；
- 无法通过技术判断消解的业务冲突；
- 用户未授权的 commit、push、PR 或 publish；
- 明显超出原始任务范围的破坏性修改。

force push 始终 block，不提供确认绕过。

## 最小问题模板

### 目标位置不确定

```text
我无法可靠确认要修改的仓库或分支。请提供目标路径与分支；在确认前我只做只读检查。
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
实现和验证可以继续，但 commit/push/PR/publish 尚未获得授权。是否执行 <specific action>？
```

用户原始指令已明确“提交并 push”时，不使用最后一个模板重复确认；仍执行 Verification、变更范围和 Publish Package Gate，且禁止 force push。

## Managed Workflow / Resume 补充

显式 workflow、bounded loop、六位任务号 resume 或 takeover 先读取现有状态并尝试确定恢复身份、冲突状态或 lease 所有权。证据足以确定且继续执行仍在授权边界内时直接继续；只有真实冲突无法消解、lease 所有权不明或风险边界需要新授权时才提出一个最小问题。普通 Direct Execution 不询问 task number、CONTEXT_ROOT、ARTIFACT_ROOT、完整 Slice Contract 或 workflow admission。

## 输出约束

普通任务只输出结果、主要修改、验证结果和必要的剩余风险。只有 `needs_user_decision|block` 才把 Policy Decision 暴露给用户；不要倾倒内部 gate YAML。
