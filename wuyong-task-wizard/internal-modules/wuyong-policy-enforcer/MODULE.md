---
name: wuyong-policy-enforcer
description: 内部统一权限闸门；对高风险动作输出确定性的 allow、block 或 needs_user_decision。
---

# Policy Enforcer

该 Module 只在动作越过普通当前工作区工程授权时 lazy-load。普通 Direct Execution 不加载本 Module 正文；Scope Lock 仍独立依据真实 Git 或 filesystem 状态执行。

## Canonical engine

```text
scripts/policy_engine.py
```

Git argv 判定的 canonical 语义见 `references/git-policy.md`，实现与回归入口分别是
`scripts/policy_engine.py` 和 `scripts/policy_selftest.py`。本文件不复制 option 或 API pattern。

根级 `scripts/policy_decision_engine.py` 和本目录 `scripts/tool.py` 只是 CLI adapter，不实现第二套政策。输入 schema 以 `templates/policy-request.schema.json` 为唯一字段事实源；serialized request 不包含 confirmation object、receipt 或授权 token，未知字段直接拒绝。

统一分类：

```yaml
path:
shell:
git:
browser:
knowledge_write:
context_write:
credential:
production:
irreversible_operation:
publish:
external_cost:
```

唯一决策集合：

```text
allow | block | needs_user_decision
```

## Explicit authorization boundaries

- force push 和 PR creation 分别要求当前用户明确授权，经 Host 的 `force_push` / `pr_creation` 动作绑定；缺少对应授权时 `block`，普通 push/publish 授权不能扩张；
- 没有用户当前消息中的显式创建新分支命令，绝对不允许创建新分支；提交代码、隔离工作、并发协作、Worktree、PR 或发布流程都不能推导该授权。新分支只接受用户当前指令的明确创建要求，缺失 `branch-creation-authorized` 时直接 `block`，不得询问或建议创建分支；
- commit、push、publish 只接受当前用户指令的动作级授权；file/root CLI 永远不能靠 JSON 中的
  normalized action、target/scope 或仿造 context 自授权 commit、push、force push、PR creation、创建分支
  或 destructive shell；
- 宿主进程内只有 `AuthorizationContext` + `evaluate_trusted_policy_decision` 可传递已核验的
  canonical action、authorization source 与 user-instruction SHA-256；destructive shell 还必须绑定
  `destructive_target_paths` 和 `destructive_scope_paths`；无宿主 signer 时不存在跨进程授权入口；
- `reset --soft|--mixed` 与 `clean -n` 是普通本地操作；会丢失内容的 Git 动作按真实风险要求
  当前用户指令，无法确定分类的 encoded shell 或 Git alias 仍 fail closed；
- destructive shell 的命令 target 与请求 `target_paths` 必须是精确相等的 canonical 集合；broad
  root/home、unknown target 或 target mismatch 直接 `block`；
- target 可确定、非 broad 且通过路径检查，但没有 Host 授权时为 `needs_user_decision`；只有 Host
  同时授权 `shell`、精确绑定 target 集合，并证明每个 target 位于授权 scope 内时才 `allow`；
  Host target/scope binding 缺失或不匹配时 `block`；
- 已授权的 destructive shell 仍必须输出 `safe_command=false`；
- 仓库内必要写入、测试/构建、已有分支切换与普通浏览器输入默认 `allow`，不需要 confirmation receipt；
- 仓库外写入、credential/secret、未请求 production mutation、不可逆外部动作和付费动作需要当前指令；
- raw evidence 不得写入 `CONTEXT_ROOT`，secret 不得写入 Markdown；
- 进程生命周期与 ownership 由 Execution Adapter 管理，不属于 Policy serialized request 或判定输入；
- Policy `allow` 不替代工程实现已有的 Scope/Verification；publication-only 动作不新建第二套工程生命周期。

## Host adapters

`scripts/runtime_observation_contract.py` 是只读观察 adapter。命令、Git、发布与其他高风险分类
直接调用本 Module 的 canonical engine，不维护另一套 task/profile gate；观察结果也不得变成产品准入门禁。
默认 `evaluate_policy_decision` 与所有 CLI 都走 untrusted/deny-privileged 路径。只有宿主从当前
user-message channel 核验授权后，才可在同一可信进程调用独立 trusted API；普通 JSON 字段、
`trusted=true` 或调用方自报 source 不构成授权证据。

## Evidence

Policy decision envelope 记录 `decision`、`reason`、`authorization_source`、
`authorization_instruction_sha256`、`authorization_scope` 和 `evidence_required_after_action`。canonical engine 的 details 可记录 category、
blocked fragments、path violations 与 secret risk；普通 GUI 输入不会生成空的 desktop/GUI risk
兼容字段，真实付费、production 或不可逆外部风险仍按动作语义判定。不得把 raw command output、
credential 或 secret 复制到决策 Markdown。

验证：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/scripts/policy_selftest.py
python3 scripts/run_git_policy_scope_selftest.py
python3 scripts/run_policy_decision_engine_selftest.py
```

平台 wrapper 仅转发到相同 deterministic self-test；Windows 可运行
`pwsh -File wuyong-task-wizard/internal-modules/wuyong-policy-enforcer/scripts/self-test.ps1`。
