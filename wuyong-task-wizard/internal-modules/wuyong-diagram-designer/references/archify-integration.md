# Archify 伴随集成

## 定位

[tt-a1i/archify](https://github.com/tt-a1i/archify) 是独立的第三方绘图引擎（MIT License）。mouse-skill 保存一个固定提交的完整上游快照，并在安装 Wizard 时把同一快照安装到技能根目录下的隐藏伴随目录。

本模块只调用 Archify 的公开命令行入口，不导入、不修改其内部实现。Archify 是新图默认绘制与交付引擎；DiagramSpec 的验证和稳定 ID（不会随重绘变化的对象标识）修改只作为既有输入的辅助能力保留。

## 格式边界

DiagramSpec 与 Archify 的类型化中间表示（Typed IR，即 Archify 接受的 JSON 图形格式）不是同一种格式。新图应直接建立 Archify Typed IR。不要把 DiagramSpec 文件直接传给 Archify，也不要在缺少明确映射规则时自动转换。

默认使用 Archify 的情况包括：

- 生成或交付 architecture、workflow、sequence、dataflow 或 lifecycle 类型的新图；
- 用户已经提供受支持的 Archify JSON；
- 用户要求 `deliver`、`compare` 或 `visual-check`。

请求无法无损映射到这五类时，应明确报告不支持或请求用户决定，不能自动切到旧 DiagramSpec 渲染器。既有 DiagramSpec 仍可验证和精确修改；确需渲染旧输入时必须把兼容路径写入任务范围，且不能用它掩盖 Archify 已发生的失败。

## 固定快照解析

`templates/archify-runtime-link.json` 按顺序描述两个相对候选：

1. 仓库中的 `3rd-project/archify` 与对应清单；
2. 安装后的 `.wuyong-third-party/archify` 与对应清单。

内部解析库 `bundled_archify_entrypoint.py` 使用 Wizard 上级目录作为解析基准。每个候选都必须满足：

- 快照目录与清单同时存在；只存在其中一项时立即阻断，不能由后续候选掩盖；
- 路径保持在允许的根目录内，仓库候选不能是链接或目录联接；
- 清单格式版本、上游仓库、提交与树标识、包名、版本和公开 `bin` 入口合法；
- 文件数量、总字节数、权限模式、路径、大小和 Git blob SHA-1（Git 文件对象摘要）与清单逐项一致；
- 不允许清单外文件、符号链接、目录联接或其他特殊文件。

完整候选校验失败时记录原因，并按运行链接中的候选顺序检查下一个完整候选；所有现存候选都无效时阻断。安装副本可以是安装器创建且指向已校验仓库快照的目录链接，也可以是逐文件校验后的复制目录。

## 调用

唯一执行入口是 `run_bundled_archify.py`。内部解析库末尾的历史 `main` 仍指向已退役的旧适配入口，不得直接执行，也不登记为模块入口。执行入口的参数就是受支持的 Archify 公共命令参数，例如：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py doctor
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py validate architecture input.json --json
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py deliver architecture input.json output.html --json
```

入口按以下顺序选择引擎：

1. 命令行中的 `--archify-bin` 或 `--archify-root`；
2. 环境变量 `ARCHIFY_BIN` 或 `ARCHIFY_ROOT`；
3. 经过清单全量校验的仓库快照或安装副本；
4. 仅当两个伴随候选都不存在时，查询 `PATH` 中的 Archify。

包装器消费位置参数，不把它们传给 Archify；命令行位置配置覆盖环境配置，同时指定 bin 和 root 会被拒绝。候选半存在或校验失败时立即阻断，不会继续查询 `PATH`。显式 root 与标准 npm 启动脚本（shim）会解析并校验受支持包内的公开入口；显式 `.mjs` 文件由 Node 直接执行。全程不使用 shell，也不在运行时联网安装或更新第三方组件。

入口代理当前上游公开帮助中的全部顶层命令：`render`、`compare`、`deliver`、`preview`、`validate`、`inspect`、`check`、`visual-check`、`guide`、`brands`、`examples`、`doctor` 和 `demo`。参数按原顺序透传。

公开不等于自动授权：`brands capture` 可能联网，`preview` 与 `deliver --open` 可能打开浏览器，`demo` 会批量写入目标目录。Wizard 必须依据本次具体参数进行风险分类并确认路径、网络和浏览器动作已获授权；包装器只限制顶层命令集合，不替代该判断。

## 授权与结果边界

伴随入口是默认绘制与交付执行点，但它只校验并启动第三方引擎，不创建路径授权。调用方必须先确认输入、输出、临时目录和可选 `--repo-root` 属于当前任务范围。`--repo-root` 可能使 Archify 对指定仓库运行只读 Git 命令，但不会因此获得修改、提交或推送权限。

Archify 返回零退出码只表示该命令成功完成。若命令要求 JSON 回执，仍应检查回执可解析、`ok=true`、输出文件存在，且文件大小和摘要与回执一致。`visual-check` 成功也只表示自动图形检查通过，不能替代对图中业务和代码事实的核验。

## 更新边界

运行入口不会更新快照。上游更新只能通过仓库维护脚本显式执行，并重新生成清单、校验完整工作树、运行安装与解析器回归测试。禁止直接修改 `3rd-project/archify` 中的上游文件来修补集成问题。
