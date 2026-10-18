# 有界本地源码检索

仅在路由的 `local_search_plan.enabled=true` 时使用。Wizard 在读取相关实现前调用已安装的
`internal-runtime/local-search/xerj_search.py`，自动完成一次检索并消费 stdout JSON。路由本身
不执行进程，`automatic_consumer=false` 如实表示调用动作由 Host 完成。普通拼写、发布、诊断、
只读冻结任务及明确禁用 XERJ 的任务不触发。没有受管 XERJ 时直接回退 `rg` 和定点源码读取，
不在任务中联网安装。

```bash
python3 <skills-root>/wuyong-task-wizard/internal-runtime/local-search/xerj_search.py \
  --install-root <skills-root> --workspace-root <project-root> \
  --query 'receipt validation' --path src --path tests \
  --no-touch src/frozen
```

`--path` 必填、可重复，仅传当前任务相关的工作区相对文件或目录；把 Scope Session 的 `no_touch`
完整转成重复的 `--no-touch`。辅助 Agent 使用自己的 assignment selector 和 ownership，不能
无条件广播或重复索引 Main 的整个范围。若没有适合的窄范围，先用文件名搜索定位，再检索。
不要为了搜索临时扩大到整个项目、外部仓库或用户目录。

入口验证安装清单、回执、锁定版本和可执行文件摘要。
入口最多复制 128 个纯文本源码文件，合计 4 MiB。副本位于工作区 `codex_artifact/xerj-query-*` 的临时投影。单文件上限 256 KiB，
扫描条目上限 4096；排除隐藏项、链接、构建产物、会话目录及常见敏感材料。`no_touch` 在读取
文件内容前排除。这是有界候选选择，不宣称覆盖完整项目；命名和内容筛选也不等于通用秘密识别器。

每次查询使用自管短进程，全部监听绑定 `127.0.0.1`，不接管现有节点。只有子进程自己的
就绪输出才能启动索引。使用纯词法检索、明确 state/data/config 路径和最小子进程环境。
不启用神经模型下载、外部语料克隆、`init`、MCP 注册、分享或反馈。

默认时间预算 45 秒，最多返回 5 条
片段。所有进程通过现有进程树管理器关闭，再清理临时投影与索引。任一清理失败时，返回
`blocked` 和 `cleanup=unverified`，保留临时目录供诊断。网络约束属于
`process-configuration-only`，不是内核网络沙箱。

结果的 `passages` 带原始工作区相对路径、可用行号、内容摘要和读取时的新鲜度。返回前复核来源
摘要，已变更、越界或未纳入投影的命中不作为证据。`authority=retrieval-candidate`，必须定点
读取原文件核实。不要把检索结果晋升为 Code Map、Business Map 或验收通过。`coverage`、
`gaps`、`truncated` 与 `honest_zero` 必须保留，零命中不能解释为事实不存在。

`ok|empty` 表示检索完成；`degraded` 表示改用 `rg`；`blocked` 表示临时目录与 `no_touch` 冲突，
或清理未能验证。前者在创建目录前拒绝；后者须如实报告并处理已创建进程。
CLI 在 `degraded` 时返回 0 以便继续工程任务，该退出码不是 Verification
Gate 的 PASS。原文件、已有索引、安装目录和用户配置不由此入口修改。

可执行自检：`python3 internal-runtime/local-search/selftest.py`；传 `--binary <verified-xerj>`
可追加真实原生二进制的索引、命中、源码不变和清理验证。Provider Hub 的 `handshake` 只证明
CLI 身份，真实检索由独立 local-search 验收。
