# Runtime Performance Before / After

基线为 `981f76f8d88f617b98227216168f738a3ae9d7c5`。wall clock 使用同机真实 wrapper；稳定回归以 Git subprocess、SHA、workspace observation 与 state validation 次数为主。

| area | before | after | improvement |
| --- | ---: | ---: | ---: |
| Scope wrapper | 794.799s | 187.760s | 76.38% |
| Verification wrapper | 272.898s | 126.790s | 53.54% |
| Workflow wrapper | 26.725s | 23.109s | 13.53% |
| Task Context wrapper | 78.333s | 57.066s | 27.15% |
| Resume wrapper | 30.626s | 23.038s | 24.78% |
| Quick | 起点未保留 wall clock（72 checks） | 41.449s（28 checks） | check 数 -61.1% |
| Full | 2107.2s | 1046.962s（105 PASS / 1 SKIP） | 50.32% |

首次最终树 Full 在 972.150s 完成汇总但为 FAIL（101 PASS / 1 SKIP / 4 FAIL）：四项均是旧测试/历史计量投影与新的 canonical CheckSpec、Tier 和 anti-regression validator 结构不一致；没有产品行为用例失败，也没有 timeout。四项最小修正并逐项 PASS 后，冻结树 Full 在 1046.962s 以 105 PASS / 1 Windows SKIP / 0 FAIL 完成；只有该 PASS 运行计作 after。

## Scope operation counts

同一 1050 tracked / 20 dirty / 50 untracked / 550 volatile ignored / 1 ignored no-touch synthetic fixture：

- 完整 create：Git `12 → 6`（-50.0%），SHA `621 → 71`（-88.57%）。
- `phase=final` audit：Git `13 → 6`（-53.85%），SHA `622 → 72`（-88.42%）。
- repository filesystem walk：`0 → 0`；单 audit full observation 仍为 `1 → 1`，没有伪报 rescan 降低。
- reclassification：当前 `0` Git、`0` observation；clean tracked files 不 hash，550 个 volatile ignored 文件在 Git 枚举前剪枝。

## Verification

- 普通 flow：`20.240s → 9.312s`（-54.0%）。语义必要的 pre/post observation 均保留。
- generated flow：`36.232s → 13.335s`（-63.2%）；完整 observation `4 → 3`，另一次变为约 2ms 的纯重分类。
- Gate 对 canonical Scope truth 的同义 reinterpretation `1 → 0`；evidence 文件 readback `2 → 1` 每命令（内存 digest 与唯一安全 readback 均保留）。
- 661 LOC 的 deployed Gate 人工镜像变为 42 LOC path-anchored loader。

## Workflow / Resume

- Workflow 只在锁内做一次 authoritative artifact integrity validation；`export_resume_packet` state load `2 → 1`。
- auto-resume workspace observation `2 → 1`、Git subprocess `8 → 4`。
- 典型 100 completed + 1 unfinished 候选的 workflow state validation 约 `204 → 2`。没有持久化 Resume index；snapshot envelope secure read 与最终 candidate revalidation 均保留。
- Workflow/Resume 分阶段 before hook 不存在，因此 post-change admission/load/save/CAS/recovery 数值仅作最终画像，不计算虚假的 phase improvement。

## Tests and complexity

明确移除 10 次重复 leaf invocation。Quick `72 → 28`；静态 Full base DAG `106 → 105`，Windows protected Full 再附加 1 个动态 all-skill aggregate，实际汇总为 106 checks。主要收益来自不再执行嵌套 composite/aggregator 内容，而不是减少发布覆盖。

一致口径 selected Python runtime LOC 为 `17039 → 17101`（+62）。Scope 与 Task Context 为 profiling、bounded ignored/index、secure ambiguity/crash handling 增长；Verification 四文件 `3092 → 2528`，其中人工 Gate mirror `661 → 42`。本轮删除 1 个无生成器/生产消费者的 capability `.source`，没有用 LOC 下降冒充性能完成。
