# Provider Hub

Provider Hub 是 `wuyong-task-wizard` 使用的内部运行库，不是公开 Skill，也不拥有任务生命周期。
它从安装根下的 `provider-runtime.json` 解析已核对的隔离安装，按能力选择一个主要 Provider 和至多
一个结构交叉检查 Provider，并通过现有进程树约束执行短生命周期命令。

Catalog 和 Lock 只描述来源与身份；命令参数固定由四个 adapter 构造。运行时不搜索全局 `PATH`，
半安装、回执丢失、版本或入口身份不一致均报告不可用。旧
`.wuyong-third-party/archify` 在一个兼容周期内可解析，但必须通过现有完整上游清单核对。
managed 安装回执必须绑定入口、解释器、实际调用的 CodeGraph 平台库及其 bundled Node（随平台包提供的
隔离 Node）摘要；Runner 在启动前重新解析，
并核对本次安装复制的 Catalog、Lock 和 Compatibility Matrix，防止调用方替换已核对的运行身份。

所有输出落在 `ARTIFACT_ROOT/providers/<provider-id>/<run-id>/`。外部输出仅形成 Candidate Bundle；
不能直接修改 Code Map、Business Map，不能把外部置信度或风险分数升级为已验证，也不能替代现有
Verification（根据真实命令和测试判断完成状态）。`network_enforcement_level` 会如实记录为进程配置级，
不会声称实施了内核级网络隔离。
运行回执分别记录原始结构化输出和 Candidate Bundle 的 SHA-256；下游再次核对能力类型和内容摘要，
握手回执或被替换的候选包不能进入 Code Map。项目索引 producer（索引写入者）通过原子运行占用串行化，
同一 Provider 与工作区不能并发改写同一索引；失败运行不会留下可供 consumer（索引读取者）使用的
`current` 标记。

当上游命令不能表达 `include`、`exclude` 或 `no_touch` 时，adapter 会拒绝运行。Graphify 原生提取
允许一个不包含阻断路径的 include 根；code-review-graph 与 CodeGraph 的全仓索引不接受无法落实的
过滤范围。Archify 相对输出路径按 `artifact_root` 解析，而不是按工作目录解析。
CodeGraph 索引固定使用项目内 `.codegraph-wuyong`，不读取或覆盖用户可能已有的 `.codegraph`；所有索引
都绑定工作区内容指纹、请求 revision、Provider 版本和 adapter 版本，陈旧索引不能继续查询。

无网络测试：

```powershell
py -3 wuyong-task-wizard/internal-runtime/provider-hub/selftests/test_provider_hub.py
```
