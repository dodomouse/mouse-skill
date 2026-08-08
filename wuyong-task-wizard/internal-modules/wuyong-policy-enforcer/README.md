# Policy Enforcer

统一确定性 Policy Gate。canonical engine 是 `scripts/policy_engine.py`；其他 Policy CLI 只做输入/输出适配，不维护第二套规则。Serialized request 没有 confirmation object/receipt/token，当前用户指令只由 same-process trusted adapter 绑定。详细合同见 `MODULE.md` 和 `templates/policy-request.schema.json`。

`wuyong-policy-enforcer` 是 Wuyong Skill Cluster 的 internal support skill，优先级 `P0`。它通过 `$wuyong-task-wizard` 的 route / phase 按需激活，不是公开入口。

## 适用场景

统一权限闸门。所有高风险动作前输出 allow / block / needs_user_decision。

## 产物

- references：协议、策略和判定规则。
- templates：本 skill 的输出模板。
- scripts：跨平台 install/self-test wrapper。

## Lazy Load Contract

- 空白 wizard 启动不得把 `wuyong-policy-enforcer` 标成 `used`。
- 只有生成当前任务需要的产物且有证据时才可 `used`。
- 不参与当前 route 时写 `conditional-pending` 或 `not-applicable`。

## 自检

```bash
bash scripts/self-test.sh
```

```powershell
pwsh -File scripts/self-test.ps1
```
