# Release Notes V8.4

## Native Codex Default

V8.4 将 Task Wizard 的默认方法执行者切换为 native Codex。调试、计划、实现、测试设计、review 和 verification 不再自动委派给 Superpowers；Wuyong 的 Policy、Path、Test Oracle、Verification 与 Publish gate 继续保留。

默认配置语义：

```yaml
default_method_provider: native-codex
external_method_provider_policy: explicit-or-opt-in
superpowers_default_enabled: false
superpowers_required: false
```

Superpowers 变为显式可选 provider。只有用户明确选择或设置兼容配置时才加载 adapter、检查 identity/trust/host catalog 并生成 provider-neutral MethodInvocation v2。旧 v1 artifact 继续可读；provider 不可用时默认回退 native Codex，严格依赖声明才阻断。

## Direct Execution And Risk-Driven Confirmation

普通分析、healthcheck、单 bug、小功能、单模块/文档/测试修改默认走 Direct Execution，不强制 Workflow Admission、任务编号、`codex_context`、`codex_artifact`、Closeout Sync Report 或 final output copy。

明确的工程请求授权当前目标仓库内相关读写与本地验证。只有仓库外写入、生产、凭据/系统配置、不可逆迁移、大规模数据删除、付费服务、目标仓库/分支不明和未授权发布等高风险边界询问或阻断。用户已明确 commit/push 时不重复确认；force push 仍禁止。

Managed Workflow 仅用于显式 workflow/loop modifier、多阶段长任务、持久化恢复、bounded recovery 或确需协调多个 work units 的任务。

## Native Engineering Rules

- Bugfix：稳定复现、证据、根因、最小修复、回归测试、验证与影响检查。
- TDD：协议、算法、转换、状态机、兼容和复杂边界优先；UI/配置/文档/探索等不机械强制。
- Review：跨模块、接口、协议/持久化、并发/资源、安全、大 diff 与发布强制独立审查；普通小改动做 scoped impact review。
- Verification：未运行命令或未检查输出/exit code，不得声称通过；无法验证保留 `unverified|partial|blocked`。

## Installer

默认 `install.sh|install.ps1` 只确保 required provider（CLI-Anything、Ralph Loop），不检测、安装、注册或校验 Superpowers。新增：

```text
--with-superpowers
--check-superpowers
--plan-superpowers-install
```

显式 Superpowers 安装继续保留 trust anchor、receipt、live hash、atomic ownership 和 no-overwrite 约束。`--skip-external-dependencies` 保持兼容。

## Compatibility

- 唯一公开入口仍为 `$wuyong-task-wizard`，不恢复固定菜单。
- 旧 Superpowers 显式调用和旧 MethodInvocation artifact 继续兼容。
- provider trust 与 adapter 代码保留，但从默认主路径移出。
- Windows、macOS、Linux 安装参数语义一致。
