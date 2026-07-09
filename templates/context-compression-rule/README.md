# Context Compression Rule Template

本模板用于提出 aiskill 原生 observation compression（观测内容压缩）/ observation intake（观测接入）规则。

规则不是 raw evidence，也不是第三方源码。它描述哪些命令输出可安全压缩、哪些行必须保留、哪些噪音可删除，以及该规则的 confidence / complaint 状态。

约束：

- raw evidence remains in `ARTIFACT_ROOT`。
- `CONTEXT_ROOT` receives compressed Markdown only。
- compressed observation 必须带 `artifact_link`；缺失时 `compression_status` 必须是 `blocked` / `invalid`，不得写入 context。
- 每条 observation 进入模型前必须先识别 `content_type` 和 `risk_level`。
- `low` 内容可以压缩；`medium` 内容可以结构化摘要但必须保留 `artifact_link` 或 `source_reference`。
- `high` / `critical` 内容只能输出索引和召回说明，不能用普通摘要替代。
- `diff_patch`、接口定义、协议字段、数据库字段、配置、业务规则、测试断言、安全策略、审查证据、project-specific 业务链路默认禁止普通压缩。
- raw stdout / stderr 先进入 `ARTIFACT_ROOT`，再由 intake 层生成 compressed Markdown / metadata / ledger。
- compression is not deletion。
- 如果用户或 agent 发现压缩隐藏了关键信息，必须记录 `need_full_output` / compression complaint，并链接 raw artifact。
- confidence below threshold disables rule。
- new or modified rules are proposals unless user authorizes persistence。

使用入口：

```bash
python3 scripts/context_observation_compressor.py \
  --command "<command>" \
  --content-type terminal_output \
  --input-file <ARTIFACT_ROOT>/raw-output/<observation-id>.txt \
  --artifact-link <ARTIFACT_ROOT>/raw-output/<observation-id>.txt \
  --format markdown

python3 scripts/context_observation_intake.py \
  --command "<command>" \
  --raw-output-file <captured-stdout-stderr> \
  --artifact-root <ARTIFACT_ROOT> \
  --context-root <CONTEXT_ROOT> \
  --observation-id <observation-id> \
  --format json
```

相关文件：

- `template.json`：单条规则示例。
- `rule.schema.json`：规则核心字段 schema。
- `examples/*.json`：常见内容类型规则示例。
