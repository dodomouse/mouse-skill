# Task Classification

Task classification 只根据任务事实选择内部 route 与执行生命周期，不显示公开菜单，也不要求用户选择执行方法。

## Route Templates

| route | 典型输入 | 默认 lifecycle |
| --- | --- | --- |
| `healthcheck` | 安装、仓库、能力一致性检查 | Direct Execution |
| `bugfix` | 可复现缺陷、回归修复 | Direct Execution |
| `code-analysis` | 架构、影响、覆盖、只读调查 | Direct Execution |
| `small-task` | 小功能、单模块、文档或普通测试补充 | Direct Execution |
| `large-playdown` | 多阶段长任务、复杂依赖、多个协调 work units | Managed Workflow |
| `takeover` | 六位任务号、已有 workflow state、无上下文承接 | resume/preflight 后决定 |

## Direct Execution

tiny/small/medium 且依赖清楚的任务默认由 Codex 连续调查、修改、验证和输出。工程动词构成当前仓库内普通写入与测试授权；不先输出等待批准的计划，不要求完整 Slice Contract、task number、runtime artifact、阶段确认或持久化目录。

## Managed Workflow

只有显式 workflow/loop modifier、多阶段长任务、需要持久化恢复、bounded recovery，或多个独立 work units 确需协调时进入。Managed Workflow 在合同允许范围内默认连续推进；不会先输出等待批准的计划再机械暂停。

## High-risk Override

仓库外写入、生产、凭据、系统配置、不可逆迁移、大规模用户数据删除、付费服务、目标仓库/分支不明和超范围破坏性修改覆盖 route 的默认授权，进入 `needs_user_decision|block`。force push 永久 block。
