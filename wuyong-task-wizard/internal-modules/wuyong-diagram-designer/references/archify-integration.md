# Archify Provider 集成

## 定位

[tt-a1i/archify](https://github.com/tt-a1i/archify) 是独立的第三方绘图引擎（Apache-2.0；过渡前的贡献保留 MIT 授权）。标准安装从 active Lock 指定的固定提交归档准备受管理副本，在全部必需 Provider 核对成功后才提交到技能安装根；普通任务不下载或升级它。

本模块只调用 Archify 的公开命令行入口，不导入、不修改其内部实现。Archify 是新图默认绘制与交付引擎；DiagramSpec 的验证和稳定 ID（不会随重绘变化的对象标识）修改只作为既有输入的辅助能力保留。

## 格式边界

DiagramSpec 与 Archify 的类型化中间表示（Typed IR，即 Archify 接受的 JSON 图形格式）不是同一种格式。新图应直接建立 Archify Typed IR。不要把 DiagramSpec 文件直接传给 Archify，也不要在缺少明确映射规则时自动转换。

默认使用 Archify 的情况包括：

- 生成或交付 architecture、workflow、sequence、dataflow 或 lifecycle 类型的新图；
- 用户已经提供受支持的 Archify JSON；
- 用户要求 `deliver`、`compare` 或 `visual-check`。

请求无法无损映射到这五类时，应明确报告不支持或请求用户决定，不能自动切到旧 DiagramSpec 渲染器。既有 DiagramSpec 仍可验证和精确修改；确需渲染旧输入时必须把兼容路径写入任务范围，且不能用它掩盖 Archify 已发生的失败。

## 运行时解析

Provider Hub 只读取技能安装根下的 `.wuyong-third-party/provider-runtime.json`，核对 Provider 版本、运行目录、绝对入口和安装回执。半安装、回执丢失、入口越界、路径链接替换或版本不一致都报告不可用，不会改用全局安装。

旧 `.wuyong-third-party/archify` 在一个兼容周期内仍可解析。兼容解析复用既有逐文件快照校验；仓库中的完整快照暂时只作为离线审计与迁移回退材料，不是标准运行优先级。`templates/archify-runtime-link.json` 仅服务旧快照校验，不是新的 active Lock。

## 调用

唯一执行入口是 `run_bundled_archify.py`。内部解析库末尾的历史 `main` 仍指向已退役的旧适配入口，不得直接执行，也不登记为模块入口。执行入口的参数就是受支持的 Archify 公共命令参数，例如：

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py doctor
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py validate architecture input.json --json
python3 wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/run_bundled_archify.py deliver architecture input.json output.html --json
```

入口默认只使用 Provider Hub 返回的受管理绝对路径。仅当受管理候选完全不存在时，命令行中的 `--archify-bin` / `--archify-root` 或同名环境变量才可作为经过包名、版本和公开入口核对的开发覆盖；同时指定 bin 和 root 会被拒绝。发现受管理候选损坏时直接报告不可用，不搜索全局 `PATH`。全程不使用 shell，也不在运行时联网安装或更新第三方组件，并设置经过审计的更新检查禁用环境。

入口代理当前上游公开帮助中的全部顶层命令：`render`、`compare`、`deliver`、`preview`、`validate`、`inspect`、`check`、`visual-check`、`guide`、`brands`、`examples`、`doctor` 和 `demo`。参数按原顺序透传。

公开不等于自动授权：`brands capture` 可能联网，`preview` 与 `deliver --open` 可能打开浏览器，`demo` 会批量写入目标目录。Wizard 必须依据本次具体参数进行风险分类并确认路径、网络和浏览器动作已获授权；包装器只限制顶层命令集合，不替代该判断。

## 授权与结果边界

伴随入口是默认绘制与交付执行点，但它只校验并启动第三方引擎，不创建路径授权。调用方必须先确认输入、输出、临时目录和可选 `--repo-root` 属于当前任务范围。`--repo-root` 可能使 Archify 对指定仓库运行只读 Git 命令，但不会因此获得修改、提交或推送权限。

Archify 返回零退出码只表示该命令成功完成。若命令要求 JSON 回执，仍应检查回执可解析、`ok=true`、输出文件存在，且文件大小和摘要与回执一致。`visual-check` 成功也只表示自动图形检查通过，不能替代对图中业务和代码事实的核验。

## 更新边界

运行入口不会更新 Provider。上游变化只能先由 `check-upstream` 报告，再经过候选准备、兼容测试和显式激活；回退使用之前保存的 active Lock 与安装回执。禁止直接修改 `3rd-project/archify` 中的上游文件来修补集成问题。
