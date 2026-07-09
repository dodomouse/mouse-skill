# CI Adapter

`wuyong-ci-adapter` 是 Wuyong Skill Cluster 的 internal support skill，优先级 `P1`。它通过 `$wuyong-task-wizard` 的 route / phase 按需激活，不是公开入口。

## 适用场景

识别项目 CI、测试、lint、typecheck、build 命令，把 CI 失败映射为 recovery task 和 verification evidence。

## 产物

- references：协议、策略和判定规则。
- templates：本 skill 的输出模板。
- scripts：跨平台 install/self-test wrapper。

## Lazy Load Contract

- 空白 wizard 启动不得把 `wuyong-ci-adapter` 标成 `used`。
- 只有生成当前任务需要的产物且有证据时才可 `used`。
- 不参与当前 route 时写 `conditional-pending` 或 `not-applicable`。

## 自检

```bash
bash scripts/self-test.sh
```

```powershell
pwsh -File scripts/self-test.ps1
```
