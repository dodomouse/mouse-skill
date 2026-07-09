# Context Budgeter

`wuyong-context-budgeter` 是 Wuyong Skill Cluster 的 internal support skill，优先级 `P0`。它通过 `$wuyong-task-wizard` 的 route / phase 按需激活，不是公开入口。

## 适用场景

上下文预算和恢复加载控制器，让 wuyong-task-context 替代原生长对话 resume。

新增 Context Load Plan 能力：读取 `TASK_CONTEXT_ROOT/shared-memory/` 和 `profiles/context-policy/*.json` (module-local)，决定 HOT 默认加载、WARM 按 profile 加载、COLD 只读索引，以及哪些 high / critical 项最终前必须召回原文。

## 产物

- references：协议、策略和判定规则。
- templates：本 skill 的输出模板。
- scripts：跨平台 install/self-test wrapper。

## Lazy Load Contract

- 空白 wizard 启动不得把 `wuyong-context-budgeter` 标成 `used`。
- 只有生成当前任务需要的产物且有证据时才可 `used`。
- 不参与当前 route 时写 `conditional-pending` 或 `not-applicable`。

## 自检

```bash
bash scripts/self-test.sh
```

```powershell
pwsh -File scripts/self-test.ps1
```

## 轻量工具

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-context-budgeter/scripts/context_load_plan.py --task-context-root <TASK_CONTEXT_ROOT> --profile codereview --format markdown
```

输出 `Context Load Plan`，包含 `hot_loaded`、`warm_loaded`、`cold_index_only`、`delayed_artifacts`、`forbidden_summary_items`、`recall_available`、`recall_required_before_final` 和 `risk_notes`。
