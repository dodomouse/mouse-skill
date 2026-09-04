# FULL 审查合同

FULL 用于全量代码审查。建立全仓索引或代码图只证明结构提取范围，不证明逐行语义审查已经完成。

## 必填覆盖率

Review Run 必须分别记录：

```yaml
static_scan_coverage:
graph_extraction_coverage:
semantic_review_coverage:
supported_languages:
unsupported_languages:
excluded_paths:
no_touch_paths:
truncated_results:
reviewed_partitions:
unreviewed_partitions:
```

存在截断或未审分区时，语义覆盖率不能为 `complete`。不支持语言、排除路径和 `no_touch` 路径必须单独报告，不能合并成“无问题”。

## 建议分区

- 聚类候选、入口、枢纽与桥接节点；
- 公共 API、持久化边界、并发与资源生命周期；
- 错误路径、安全敏感路径和复杂函数；
- 跨模块依赖、关键业务流程；
- 测试以及未覆盖路径。

Provider 的 community（结构聚类候选）只用于安排分区，不自动成为模块或业务领域。高风险分区执行语义审查；其余范围至少执行确定性结构检查，并如实区分两类覆盖率。

## 选择 Provider

Code Map 保持实现事实负责人；Graphify 提供多来源结构候选，CodeGraph 提供精确符号定位，`code-review-graph` 提供结构影响与测试缺口候选。按分区选择主要 Provider，必要时最多增加一个结构交叉检查 Provider，不无条件运行三套完整索引。

## 停止条件

预算或输出上限导致截断时，保存 shown/total、已审分区和未审分区，返回 `partial` 或 `unverified`。不得用“全仓图已建立”代替语义审查覆盖率。
