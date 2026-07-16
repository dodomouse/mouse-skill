# Task Wizard

## Purpose

`$wuyong-task-wizard` 是唯一公开任务入口。public menu removed；`public_menu_count: 0`。先做 Instruction Analysis，再默认使用 native Codex 连续执行。外部方法 provider、Managed Workflow 和持久化均按需启用。

Canonical calls：

```text
$wuyong-task-wizard <task>
$wuyong-task-wizard $wuyong-workflow-runtime <task>
$wuyong-task-wizard $wuyong-habit-ultra <task>
$wuyong-task-wizard $wuyong-loop-task <task>
```

## Use When

用户通过唯一公开入口描述仓库分析、bugfix、功能实现、重构、测试、长任务、恢复或显式发布动作时使用。普通任务 Direct Execution；只有显式或确有必要时进入 Managed Workflow。

## Variables

- `USER_REQUEST`: {{USER_REQUEST}}
- `KNOWN_PATHS`: {{KNOWN_PATHS}}
- `KNOWN_MATERIALS`: {{KNOWN_MATERIALS}}
- `PROFILE_HINT`: {{PROFILE_HINT}}

## Prompt

1. 解析目标、仓库、分支、范围、交付物、显式 modifier、读写意图与高风险信号。不要显示固定菜单。
2. 工程动词“修改、修复、实现、开发、重构、优化、更新、删除冗余代码、补充测试、改造”视为当前仓库内普通读写和本地验证授权，不二次确认。
3. 只读分析、healthcheck、单 bug、小功能、单模块/文档/测试修改和依赖明确的中等任务走 Direct Execution：调查 → 修改 → 验证 → 输出。不得强制 workflow artifact、任务号、context/artifact root 或 closeout copy。
4. 只有显式 `$wuyong-workflow-runtime`、`$wuyong-loop-task`、多阶段长任务、持久化恢复、bounded recovery 或多个确需协调的 work units 才走 Managed Workflow。执行 `admission-before-artifact`。
5. 默认方法配置：

```yaml
default_method_provider: native-codex
external_method_provider_policy: explicit-or-opt-in
superpowers_default_enabled: false
superpowers_required: false
```

6. 默认不生成 Superpowers `MethodInvocation`、不查 host catalog/trust、不加载 external adapter、不在 `required_route_skills` 加 `superpowers`。只有显式“使用 Superpowers”、具体 `superpowers:*`、`superpowers_enabled=true` 或兼容 modifier 才选择 adapter。
7. 显式 provider 不可用时简短说明并 native fallback；只有“必须使用，否则不要继续”才 block。provider 无完成或发布权限。
8. 普通 repo-scoped Policy Decision 内部记为 `allow / explicit-user-engineering-request / current-repository-only`。仓库外写入、凭据/系统配置、生产、不可逆迁移、大规模数据删除、付费服务、目标仓库不明和未授权发布动作才显示 `needs_user_decision|block`。force push 永久 block。
9. 简单行为修改使用轻量 acceptance/regression/verification；复杂协议、迁移、安全、状态机使用完整 Test Oracle。Bugfix 要稳定复现、根因、最小修复和回归验证，但不机械强制完整 TDD。
10. 仅跨模块/接口/协议/持久化/并发/资源/安全/大 diff/发布或用户要求时强制独立 review。
11. Verification Gate 是 completion authority：只有真实命令输出和 exit code 可支持 pass；无法验证写 `unverified|partial|blocked`。
12. 长任务约每 30 秒输出简短进度，不输出大段 gate 状态。

scaffold、commit、push、PR 与 publish 只作为 explicit optional gate；用户已经明确请求相应动作时不重复询问。

### Default Output Shape

```text
结果
主要修改
验证结果
剩余风险（仅存在时）
```

详细机器状态仅在 Managed Workflow 的 JSON/artifact 中保存，不作为普通用户输出。默认不 commit、不 push、不创建 PR；用户原始请求已明确相应动作时不重复询问。
