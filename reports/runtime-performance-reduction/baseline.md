# Runtime Performance Baseline

基线提交：`981f76f8d88f617b98227216168f738a3ae9d7c5`（当前 `main` 与远端 HTTPS `main` 一致）。

本阶段先测后改。Scope standalone 在本机实际为 **794.799 秒**，比历史约 599 秒更慢；Verification selftest 为 **272.898 秒**，Workflow 为 **26.725 秒**，Task Context 为 **78.333 秒**，Resume 为 **30.626 秒**。同一提交已有 protected full 证据为 **2107.2 秒**。此前 quick/autonomy 运行没有保留 elapsed，故标为 `unverified`，不虚构数值。缺少旧 phase hook 的 Workflow/Resume/legacy/no_touch 分阶段数值在 JSON 中明确标记为“优化后补测”，不用于计算 before/after 改善率。

## Scope

- 同规模 synthetic fixture 的旧完整 create 实测 7.508s、12 个 Git subprocess、621 次 SHA；真实工作树另一次冷启动观测约 26.7s，二者不混算。
- ordinary audit 内部 observation 静态路径为 9 个 Git subprocess；完整 pre-verification API 加 Session load 为 11 个，`phase=final` 再含 close，共 13 个。
- 每次 capture 都执行全量 ignored Git enumeration；本工作树枚举 504 个 ignored 项，其中 448 个判为 volatile、56 个内容 SHA（492,298 bytes）。
- Python repository walk 为 0；问题是 Git 的无界 ignored enumeration，不是 `os.walk`。
- active-write lease 在默认全局 session root 扫到 stale legacy temp session 时直接失败；隔离 root 的登记仍约 5.8s。

## Verification

- ordinary flow：20.240s；2 次 Scope audit 共 13.069s（64.6%），command 315.7ms，Gate 1.09ms。
- generated-diff flow：36.232s；4 次 Scope audit 共 25.875s（71.4%）。
- 当前 runner 捕获后再次读取 evidence 文件计算 SHA；Gate 还存在 canonical audit 后的同义投影/解释。

## Workflow / Resume

- Workflow selftest 26.725s。`export_resume_packet` 可在同一调用链两次 load state，并重复 artifact integrity hash。
- Task Context selftest 78.333s，Resume selftest 30.626s。候选发现对每个历史 task 完整 secure read/parse/workflow validation，选中后又加载一次。
- Resume rank 将 recency 混入 dominance，导致不同目标的 latest candidate 几乎总成为唯一 winner。

## Tests

| check | seconds | source |
| --- | ---: | --- |
| Scope wrapper | 794.799 | 本任务、修改前实测 |
| Verification wrapper | 272.898 | 本任务、修改前实测 |
| Workflow wrapper | 26.725 | 本任务、修改前实测 |
| Task Context wrapper | 78.333 | 本任务、修改前实测 |
| Resume wrapper | 30.626 | 本任务、修改前实测 |
| protected full | 2107.2 | 同一 commit 的既有真实报告 |
| quick / autonomy elapsed | unverified | 同一 commit 未保留 elapsed |

机器可读详情、统计口径与未单独 instrument 的 microstep 见 [baseline.json](baseline.json)。
