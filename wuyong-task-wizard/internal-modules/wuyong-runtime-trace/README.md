# Runtime Trace

`wuyong-runtime-trace` 是 Wuyong Skill Cluster 的 internal support skill，优先级 `P0`。它通过 `$wuyong-task-wizard` 的 route / phase 按需激活，不是公开入口。

## 适用场景

运行时可观测性 / 事实记录器，记录 Codex 实际做了什么，而不是只相信最终回答。

Context Intelligence 场景下，它还记录压缩、索引、风险保留、召回、shared-memory 去重和 agent context reuse 事件。事件只允许 metadata 字段：task_id、run_id、agent_id、item_id、event_type、content_type、risk_level、source_reference、artifact_link、reason、timestamp；禁止 raw payload。

## 产物

- references：协议、策略和判定规则。
- templates：本 skill 的输出模板。
- scripts：跨平台 install/self-test wrapper。

## Lazy Load Contract

- 空白 wizard 启动不得把 `wuyong-runtime-trace` 标成 `used`。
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
python3 wuyong-task-wizard/internal-modules/wuyong-runtime-trace/scripts/tool.py append-event --trace trace.json --event context-event.json
python3 scripts/run_runtime_trace_context_events_selftest.py
```
