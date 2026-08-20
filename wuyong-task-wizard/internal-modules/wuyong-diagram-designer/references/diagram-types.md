# Diagram Type Routing

request 使用 mouse-skill canonical kind；adapter 依据本表映射 Archify 当前公开 type。不得为了统一后端而把所有图强行映射为 architecture/workflow。

## Class A：自然映射

| Mouse kind / intent | Archify type | 说明 |
| --- | --- | --- |
| `architecture` | `architecture` | 系统边界、组件与关系 |
| `component` | `architecture` | 组件/接口关系 |
| `deployment` | `architecture` | 部署节点与关系；deployment-specific语义必须能由公开 IR 表达 |
| `topology` | `architecture` | 网络节点/连接关系；不承诺专用网络仿真符号 |
| `dependency` | `architecture` | 依赖图 |
| `flowchart` | `workflow` | 流程与分支 |
| `workflow` | `workflow` | Archify 原生 workflow kind |
| `swimlane` | `workflow` | 参与方/责任泳道 |
| `sequence` | `sequence` | 调用、消息或 API interaction |
| `data-flow` | `dataflow` | 数据流与 lineage |
| `dataflow` | `dataflow` | Archify 原生 dataflow kind |
| `state-machine` | `lifecycle` | 状态与 transition |
| `lifecycle` | `lifecycle` | 生命周期 |

`approval flow`、`diagnostic flow`、`release flow` 等 intent 先归一化为 `flowchart` 或 `swimlane`，再路由到 workflow。`API interaction` 归一化为 sequence，`data lineage` 归一化为 data-flow。

若具体 request 包含 engine type 无法表达的 required capability，即使 kind 在 A 表中，也必须降为 B/C 并记录原因，不能只按名称声称无损。

## Class B：可映射但有明显语义损失

| Mouse kind | 候选 Archify type | 必须声明的损失 |
| --- | --- | --- |
| `decision-tree` | `workflow` | tree-specific hierarchy/layout 与非流程分支语义 |
| `entity-relationship`（仅概念实体/关系） | `architecture` | ER cardinality、keys、attributes 与专用 notation 不受保证 |

Class B 默认 `semantic_loss=reject`。只有 request 显式 `allow`，且任务 acceptance 不要求被损失的语义，才可调用候选 type；loss 列表必须进入 result。否则进入 fallback eligibility。

## Class C：Archify 当前不支持

| Mouse kind | 原因 |
| --- | --- |
| `organization` | 组织层级/汇报语义不是当前公开 type contract |
| `infographic` | 自由工程信息图/版式不是 deterministic diagram type |
| 完整 ER capability intent | cardinality、keys、attributes、ER notation 是必需语义；应在 request 形成前按 C 拒绝/回退 |

Class C 不设置 engine type。仅在 fallback policy 明确允许且 legacy backend 满足 required capabilities 时使用 legacy，否则返回 `CAPABILITY_UNSUPPORTED`。

## Operation capability

- `validate` / `deliver`：仅对当前确认支持的五种 Archify type 调用。
- `visual-check`：针对已交付 HTML；若 request 设置 `required`，它是必需 capability。
- `compare`：仅 `architecture`；其他 type 直接 `CAPABILITY_UNSUPPORTED`。
- `patch`：是 mouse-skill orchestration；修改 source 后仍需对应 type 的 validate/deliver。
- standalone SVG/PNG export：Archify 2.16 已提供公开 `export` contract；本模块只编排并验证该原生能力，不重写 renderer。

每次 routing 都必须返回 `requested_type`、`engine_type`、`mapping_class`、`semantic_loss` 与 `required_capabilities`。
