# Diagram Capability Contract

本模块的稳定边界是 mouse-skill 领域 contract，不是另一套 Diagram IR。Archify Typed IR 与 receipt schema 仍由独立 Archify 项目拥有；adapter 只传递 source reference、调用公开 CLI，并保存 receipt 的 opaque JSON object。

## DiagramRequest v1

`templates/diagram-request.schema.json` 的主要字段：

| 字段 | 含义 |
| --- | --- |
| `schema_version` | 固定为 `wuyong-diagram-request/v1` |
| `request_id` | 本次 facade 请求的稳定关联 ID |
| `operation` | `validate`、`deliver`、`compare` 或 `patch` |
| `diagram_type` | mouse-skill canonical diagram kind；由 routing table 映射 engine type |
| `source` | `{format,path}`；format 只能显式为原生 Archify IR 或 legacy DiagramSpec 1.0 |
| `baseline` | `compare` 必需的基线 source；其他操作为空 |
| `patch` | `patch` 必需的 stable-ID patch reference；其他操作为空 |
| `output` | artifact/patched-source 路径、可选 SVG/PNG export、quality 与 visual-check policy；Archify 为 `standard|showcase`，legacy compatibility 为显式 `legacy_basic` |
| `repository` | 可选 repo root；只有 Archify 支持该命令/type 时传递 |
| `backend_policy` | required/preferred、是否允许 legacy、是否允许有损映射 |

后端安装配置不属于 DiagramRequest。executable、install root、timeout 和临时目录由 adapter deployment/configuration 管理，避免请求被某一台机器的路径污染。

原生 `archify_typed_ir` 文件必须作为 opaque source 处理：adapter 不复制其 schema、不把其字段变成 mouse-skill contract，也不重排或重写未被明确 patch 的数据。

当 `visual_check=required` 时，artifact 目录必须与 source、baseline、patch、patched-source
目录隔离；CLI 的 request/result 文件也必须位于 artifact 目录之外。Archify 的 sidecar 名称由
engine receipt 拥有，这个隔离规则用于在 invocation 前保护输入和 facade evidence，不依赖
mouse-skill 复制或猜测 viewer/visual-check 内部命名。

## DiagramResult v1

`templates/diagram-result.schema.json` 的顶层状态 `adapter_status` 必须来自有限枚举：

```text
SUCCESS
INVALID_REQUEST
UNAVAILABLE
VERSION_UNSUPPORTED
CAPABILITY_UNSUPPORTED
INVOCATION_FAILED
VALIDATION_FAILED
DELIVERY_FAILED
VISUAL_CHECK_FAILED
EXPORT_FAILED
COMPARISON_FAILED
PATCH_FAILED
LEGACY_FALLBACK_FAILED
```

结果必须同时记录：

- `backend`：选择的 backend、availability、已确认版本与 capability evidence 来源；
- `routing`：requested type、engine type、A/B/C mapping class、semantic loss、required capabilities；
- `compatibility`：原生/旧输入模式与显式 migration status；
- `fallback`：是否选择、为何允许/拒绝、原始状态与最终 backend；
- `engine_evidence`：每个 CLI phase 的 argv、exit code、receipt、stdout digest、diagnostics 与 artifact digest；
- `task_verification`：固定由 adapter 写为 `not_evaluated`，等待 Verification Gate 独立判断。

request 自身无效、尚未开始 backend/routing 判断时，result 使用 `backend.availability_status=NOT_EVALUATED`、`routing.mapping_class=UNCLASSIFIED` 与 `compatibility.input_mode=unknown`，而不是伪造探测结论。

Archify receipt 的 `raw` 内容是 opaque evidence。mouse-skill schema 只定义容器和常用关联元数据，不复制 Archify receipt schema，也不把某个 engine 版本的全部字段提升为自己的事实源。normalized diagnostic 可携带 `subject`、`evidence`、`supported_fixes` 和原始 `engine_details`；这些字段是 evidence projection，不改变 Archify 对 diagnostic contract 的所有权。

## 两层 evidence

```text
Archify validation / delivery / visual-check
                |
                v
      DiagramResult.engine_evidence
                |
                v
       wuyong-verification-gate
                |
                v
     task scope/source/truth/completion
```

`engine_evidence.status=pass` 只说明公开 engine command 与 receipt 通过。它不能证明 source 描述的真实系统、业务规则或代码事实正确，不能设置 task PASS。adapter 输出的 `task_verification.status` 必须保持 `not_evaluated`。

Direct Execution 把 result、receipt digest、artifact digest 作为当前 Verification Gate evidence，不创建持久化 runtime。Managed Workflow 由 Wizard 与 Workflow Runtime 持久化链接和 provenance；本模块不写 task lifecycle。

## 不变量

- 任何不认识的 request schema、operation、type、receipt 或 status 都 fail closed。
- process exit code、`termination_reason=completed` 与 receipt 必须同时满足对应命令 contract；不得只看 stdout 文本包含 `PASS`。
- stdout/stderr 分别有硬字节上限；超限或 timeout 必须终止完整 task-owned process tree，并记录 observed bytes/SHA、截断状态和终止原因。
- artifact digest/bytes 与 receipt 不一致时失败。
- 请求 export 时，SVG/PNG 必须是新的隔离路径，签名、bytes/SHA 与 public export receipt 全部一致；不得从 HTML 自行抽取或复刻 exporter。
- `validate` 成功不得声称生成 artifact；任何成功 phase 提供的 artifact 都必须重新计算 bytes/SHA-256。
- `visual-check` 的自动 containment/capture/objective PASS 不等于人工 visual review；人工状态仍为 `pending`。
- error path 也必须返回可解析的 `DiagramResult`，保留已获取的 command evidence。
