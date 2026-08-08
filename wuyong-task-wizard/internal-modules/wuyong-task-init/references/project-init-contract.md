# Project Init Contract

## 输入

- 绝对、规范化的 `project_root`；
- `existing-project|greenfield-project`；
- allowed / excluded / no-touch / unreadable paths；
- 当前 initialize/refresh 指令（统一授权项目内必要产物）。

## 动作

| 命令 | 默认读写 | 成功输出 |
| --- | --- | --- |
| `plan` | 只读 | 检测结果、建议写入和授权缺口 |
| `initialize` | 任务级授权后写 | 五个配置及必要领域/Agent 产物 |
| `refresh` | 任务级授权后写 | 仅重算已选择且新鲜度发生变化的产物 |
| `validate` | 只读 | 结构、引用、授权语义和新鲜度报告 |
| `freshness` | 只读 | `fresh|partially_stale|stale|unknown` |

## 状态与退出码

```text
0  pass | planned | fresh | unchanged | already_current
2  blocked（授权、路径、冲突、不可读或安全边界）
3  partial | stale | partially_stale | unknown | unverified
4  failed（解析、Schema、事务或内部错误）
```

`validate` 的结构通过不把 domain proposal 升级为已验证；初始化 manifest 的 domain
状态仍保留 `proposal|partial|blocked`。项目内产物共享当前任务授权，不再拆分确认。

`knowledge.domainLanguage` 与 `knowledge.decisionRecords` 仅作为
`project.agent-profile.json` 的可选入口。术语的 `role/authoritySource` 明确区分
Business Map projection、用户维护的 authoritative input、proposal 与无来源状态。
初始化和刷新不会为缺失资料创建 `CONTEXT.md`、glossary、ADR 或 decisions 占位文件，
也不会把 Business Map claim/term 复制成平行事实源。

## 幂等与恢复

- manifest 保存除自身外的 task-init-owned 文件摘要；
- 重复运行前复核摘要；普通可重算 owned 文件仍防止无关覆盖，AGENTS 明确受管理区域可备份后修复；
- 相同来源和输入复用原 `generatedAt`，不制造时间戳 Diff；
- 所有候选内容先在内存和仓库外临时目录生成并校验；
- 多文件提交失败时回滚本次已替换文件，manifest 最后写入；
- 不执行 restore、reset、checkout 或其他 Git 恢复。
- 在 transaction admission 前，对最终 candidate set（基础配置、`.code-map/**`、Business Map、
  `AGENTS.md`、修复备份和 manifest）统一应用 `no-touch` / `unreadable` 硬边界；任一命中时零写入阻断。
