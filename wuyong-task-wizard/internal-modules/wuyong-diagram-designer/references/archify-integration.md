# Archify Integration

## 外部依赖

```text
External engine: tt-a1i/archify
License: MIT
Integration: public CLI only
```

mouse-skill 不 vendor、复制、fork 或 import Archify 源码，不读取 renderer/layout/validator/viewer internals。Archify 应以独立 package/install/repository 升级和测试；本地开发仓库路径不属于正式 contract。

## 发现与配置

adapter 按以下顺序查找 executable，并记录实际来源：

1. 调用方显式 executable；
2. `ARCHIFY_BIN`；
3. configured install（可由 `ARCHIFY_ROOT` 定位公开 package/bin）；
4. `PATH` 中的 `archify`。

正式实现不得硬编码开发机路径。所有进程必须使用 argv list，不经 shell 拼接；Windows/POSIX 都应正确保留空格和 Unicode 路径。调用方应能显式配置 timeout、`TEMP`/`TMP` 与 output root，且 adapter 不自动安装 Node、浏览器或 Archify。Wizard Scope/Policy 必须在调用 facade 前批准并锚定读写路径；adapter 只校验输入不可变性、输出不与输入 alias、receipt/path containment 等进程边界完整性，不是新的路径授权事实源。

adapter 只向外部进程继承运行所需的环境变量 allowlist，明确丢弃 token/secret/password/cookie/private-key、`NODE_OPTIONS` 与 `NODE_PATH`；stderr evidence 在归一化前再次脱敏。stdout/stderr 采用有界流式采集，超限即 fail closed 并终止 task-owned process tree；timeout 同样必须清理 Node/Chrome 等后代进程，不能仅终止直接 CLI 进程。

Windows `PATH` 上若发现标准 npm `.cmd`/`.bat` shim，adapter 不执行或解析该 shell shim；它只可从
shim 邻接的 `node_modules/archify/package.json` 读取公开 `bin.archify`，验证 resolved entry 仍位于
该 package root 内，再直接启动 Node entry。无法证明 containment 的 metadata 或非标准 shim 必须
返回 `UNAVAILABLE`，调用方可改用 explicit executable/`ARCHIFY_ROOT`。

`visual-check` 会在 HTML 旁创建 engine-owned receipt、contact sheet 与 screenshots。需要该 phase
时，facade 在 invocation 前要求 artifact 目录与 source/baseline/patch/patched-source 目录隔离；
CLI request/result 也不得放在 artifact 目录中。这样无需了解 sidecar 内部命名，也能避免 engine
输出覆盖输入或 mouse-skill evidence。

## 依赖的公开命令

标准 artifact delivery：

```text
archify validate <type> <input.json> --quality <profile> --json [--repo-root <path>]
archify deliver <type> <input.json> <output.html> --quality <profile> --json [--repo-root <path>]
archify export <output.html> --svg <output.svg> --png <output.png> --json
archify visual-check <output.html> --json
```

公开但不作为本集成验收路径的 renderer/advice surface：

```text
archify render <type> <input.json> [output.html] [--quality standard|showcase] [--repo-root <path>]
archify guide [scenario or question] [--json] [--lang en|zh]
```

`render` 没有 formal JSON receipt/final artifact checker，`guide` 只提供建模建议；adapter
不以它们证明 diagram validity。

architecture delta：

```text
archify compare architecture <base.json> <head.json> <output.html> --json [--receipt <path>] [--quality <profile>] [--repo-root <path>]
```

能力/环境诊断可调用：

```text
archify doctor
```

但当前 `doctor` 是 human-readable，不得把自由文本解析当成稳定 version/capability contract。`guide --json` 是建模建议，不是 validation 或 completion evidence。`render` 不提供 formal JSON receipt，因此不用于默认集成事务；默认使用 `deliver --json`。

当前 engine type 只有：

```text
architecture | workflow | sequence | dataflow | lifecycle
```

只有 `architecture` 支持 `compare`。未确认的 type/command/quality/profile 必须返回 `CAPABILITY_UNSUPPORTED`，不得试探执行后假装成功。

`--repo-root` 仅允许 architecture 请求。该参数可能使独立 Archify 运行只读 Git 命令以形成 repository evidence；mouse-skill 不因此取得提交、推送或修改仓库的权限。

## 版本与能力检测

adapter 维护明确的兼容版本/能力矩阵。版本 evidence 只能来自稳定公开元数据或未来的机器可读命令；PATH-only executable 若无法提供可信版本，不得凭 banner 猜测兼容性。可接受来源必须记录在 `backend.capability_source`：

- `package_metadata`：配置安装的公开 package metadata；
- `known_version_contract`：由外部配置显式固定并满足兼容矩阵；
- `unknown`：无法证明，fail closed 为 `VERSION_UNSUPPORTED`。

mouse-skill 0.2 的兼容基线是 Archify `>=2.15.0,<3.0.0`、receipt `schemaVersion=1`。公开 `--help` 可作为该受限版本区间内 command/type presence 的 compatibility guard，但不是可无限外推的机器 capability schema；任何未识别输出都 fail closed。

`doctor` 可帮助诊断 executable、Node/Chrome 等环境，但不能代替每个请求对 command/type capability 的确定性判断。

## Invocation 与 receipt

每个 phase 至少记录：

- 无 shell 的 argv；
- return code、timeout 状态；
- stdout SHA-256 与 stderr 的有界摘要；
- JSON receipt 是否成功解析、receipt schema version 与完整 opaque `raw` object；
- engine diagnostics；
- artifact 路径、media type、bytes、SHA-256 与 receipt digest match。

规则：

- exit code 非零一律不是 PASS；
- exit code 为零但 JSON 缺失、混入不可解析内容、`ok` 非 true 或 contract 不受支持，一律 fail closed；
- `validate` failure → `VALIDATION_FAILED`；`deliver` failure → `DELIVERY_FAILED`；
- `deliver` 的 stdout raw bytes 必须与同 stem receipt sidecar 完全相等，sidecar 必须绑定原 source 与最终 HTML identity；不一致即 `DELIVERY_FAILED`；
- `export` failure → `EXPORT_FAILED`；成功 receipt 必须绑定输入 HTML 与输出 SVG/PNG，且签名、bytes/SHA-256 经独立重算一致；
- `visual-check` exit 0 且有效 receipt 才是 automated PASS；exit 1 → `VISUAL_CHECK_FAILED`；exit 2（例如 Chrome unavailable/skipped）也不是 PASS；
- delivery artifact 必须存在并与 receipt digest/bytes 一致后才进入 provenance；
- 不得因 legacy fallback 覆盖已经执行过的 Archify failure。

## 当前公开 contract gap

`ARCHIFY_GAP`：当前 CLI 缺少机器可读的 version/capability discovery（例如 `doctor --json`）。adapter 可用公开 package metadata或显式 known-version configuration 解决已配置安装；无法证明版本的 PATH-only 安装必须 fail closed。建议 Archify 未来提供 version/capability JSON，但这不要求 mouse-skill 修改 Archify。

已解决的历史 `ARCHIFY_GAP`：Archify 2.15 尚无统一 unattended standalone SVG/PNG export JSON receipt contract。Archify 2.16 已提供公开 `export --svg --png --json`，并进入 mouse-skill 兼容矩阵；mouse-skill 仅校验 public receipt 与文件 identity，不自行实现或复制 exporter。

`ARCHIFY_GAP`：`visual-check` 结果不是与 validate/deliver 完全相同的 structured diagnostics envelope。adapter 只保留其公开 receipt 为 opaque evidence，不虚构 diagnostics。

## Fake/unit 与真实 E2E

常规 selftest 通过 fake CLI 覆盖 unavailable、version/capability、receipt、timeout、digest、path 与 process lifecycle 等 deterministic 边界；这些结果不证明真实 Archify 可以渲染任一 Typed IR。真实验收必须使用独立安装的公开 CLI，运行五类 deliver + export + visual-check、architecture compare 与 stable-ID patch 后的 validate/deliver/export/visual-check，并把全部输入、输出和 sidecar identity 写入仓库外 D 盘 evidence。两类测试都不得把 engine PASS 改写成 task PASS。

Wave D3 的真实 opt-in run 已用 Archify 2.16 验证 `architecture|workflow|sequence|dataflow|lifecycle` 五类 deliver + SVG/PNG export + visual-check、`compare architecture`，以及 mouse stable-ID patch 后的 validate/deliver/export/visual-check。compare 只要求公开 compare receipt、base/head identity、完整性和 delta 输出摘要，不虚构未请求的 visual-check。十项 automated visual objectives 均通过并投影五类 SVG/PNG 到仓库 review bundle；人工视觉审查仍为 `not_performed`、`visual_review_status` 仍为 `pending`，task verification 仍为 `not_evaluated`。除此矩阵之外的类型仍未验证；常规 fake tests 与 hermetic runner contract tests 不得冒充这次外部引擎运行。稳定摘要见仓库根 `docs/architecture/archify-diagram-e2e-evidence.md`、`docs/architecture/archify-diagram-visual-acceptance.md` 与 `docs/architecture/wave-d3-diagram-review/manifest.json`。
