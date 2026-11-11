# 上游来源与升级

源工程：`https://github.com/QingYunA/answer-me-with-html.git`，MIT License。
完整固定提交、版本、Git blob、SHA-256、文件模式与大小以仓库
`3rd-project/answer-me-with-html.upstream.json` 为准。
`3rd-project/answer-me-with-html/` 保存 Git 提交中的完整树，包含原始许可证、源码、测试与发布 bundle。
源 checkout 中未提交或未跟踪的文件不进入快照，源目录保持只读。
当前固定提交 `edccab07c012e2141585f8ddb18a62e01664fa2b` 仍使用上游版本号 `0.5.11`，因此升级身份以完整提交为准。
本次同步包含状态机、类图、接口合同组件与明暗配色修复；独立运行 bundle 与完整快照一致。

公开 skill 仅携带 `scripts/vendor/am.mjs` 和原始 `LICENSE`，两者与快照逐字节一致；该目录不包含上游 `SKILL.md`。
正常安装只复制 `wuyong-answer-html/`，无需上游 checkout、全局 am 命令或 node_modules。
原始上游 skill 和 plugin metadata 仅在非安装源码快照中留作来源，不参与发现、路由或安装。

在 mouse-skill 仓库根运行：

```bash
python3 scripts/update_answer_html_snapshot.py verify
python3 scripts/update_answer_html_snapshot.py check --source /path/to/answer-me-with-html --ref HEAD
python3 scripts/update_answer_html_snapshot.py sync --source /path/to/answer-me-with-html --ref <full-commit>
python3 wuyong-answer-html/scripts/selftest.py
python3 -m unittest discover -s test -p 'test_answer_html_snapshot.py'
```

`check` 对比本地上游 checkout 指定提交；它不 fetch 或访问网络。需要最新版本时，先按用户的升级指令更新该 checkout，再用固定提交同步。
`sync` 从 Git 对象导出全部文件并验证后替换源码快照和分发 bundle，不创建分支，不提交，不推送；发现快照或分发 bundle 被本地修改就停止，保留修改。
同步失败时报告原始错误；不能绕过完整性核验覆盖本地定制。进程中断可能留下 `.answer-html-sync-*` 备份，应先检查这些文件和正式路径再恢复，不能把半完成同步当作成功。

升级后核对 Node engines、上游 CLI 参数及适配器合同，运行上游原生测试（在任务产物目录中的临时副本安装锁定依赖）、本地适配器测试和仓库正式检查，再更新 skill VERSION/版本注册表与 capability 派生索引。路径策略不修改上游文件；原始 bundle 随快照同步，禁止使用上游自动更新或 `npx skills update` 覆盖本地 skill。
