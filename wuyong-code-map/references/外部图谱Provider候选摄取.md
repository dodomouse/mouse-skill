# 外部图谱 Provider 候选摄取

## 适用范围

当外部工具已经生成图谱 artifact，且任务要把它作为 Code Map 候选输入时使用本合同。入口为
`scripts/external_graph_provider_intake.py`，manifest 必须通过
`templates/external-graph-provider-intake.schema.json`。

## 不变量

- 只读取调用方显式指定的 artifact 与 manifest；不安装、导入或执行 provider。
- revision 与 artifact SHA-256 必须固定；规范化 manifest/candidates 摘要和 extractor version
  同时进入 Evidence 与 ChangeSet identity。
- coverage、capabilities、gaps 和 source paths 必须显式且互相一致。
- 输出永远是 candidate-only、`unverified`、低置信度、非阻断 Graph IR changeset；provider 自述
  不能设置 verified、freshness 或 Verification PASS。
- `base_revision=0` 可生成 `initial_add`；非零 revision 必须提供 `--base-graph`，且其
  graph id、namespace、revision 和 digest 必须匹配。后续 provider snapshot 输出可直接应用的
  `delta_against_base_graph`，已有事实进入 update，新事实进入 add，消失事实显式 remove。
- provider 不得覆盖同 ID 的非 provider 事实，也不得在未显式处理保留的 incident
  edge 时删除节点；这些冲突 fail closed。
- 无效输入 fail closed，不写 Code Map，也不隐去 coverage gap。

固定 `tirth8205/code-review-graph` revision 的本次采纳依据见
`../../upstream-audits/code-review-graph-adoption.md`；该文件记录概念级 no-vendor 决策，不构成
provider 安装或运行授权。

## 验证

```bash
python3 wuyong-code-map/scripts/external_graph_provider_intake_selftest.py
```
