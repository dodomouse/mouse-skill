# 绘图能力按需启用

本说明把公开 `$wuyong-task-wizard` 的绘图意图接到内部 `wuyong-diagram-designer` 模块。它不增加用户入口，也不单独决定任务是否完成。

## 触发条件

只有用户明确要求生成、验证或修改工程图形时，路由结果才应包含 `wuyong-diagram-designer`。明确的“只要文字”“不要画图”等否定要求优先；普通分析任务不得加载模块、创建图形目录或启动绘图进程。

模块被选中后，Agent 读取 `MODULE.md` 和与当前任务相关的最少参考文件，依据用户输入与可信工程资料建立 Archify Typed IR（引擎接受的类型化 JSON 图形格式），再通过固定伴随组件完成验证与交付。用户不需要选择内部模块或后端。

## 默认运行链路

```text
明确绘图意图
    → 加载 wuyong-diagram-designer
    → 建立或读取 Archify Typed IR
    → run_bundled_archify.py validate
    → run_bundled_archify.py deliver
    → 按验收条件运行 visual-check
    → 查看最终载体的实际渲染
    → 交付图形、验证结果和已知限制
```

缺少关键分支、节点或连线语义时，只询问完成图形所需的最少信息。Archify 当前只支持 architecture、workflow、sequence、dataflow 和 lifecycle；不能无损归入这五类的请求不得静默改用旧渲染器。

## DiagramSpec 辅助能力

仓库原有 DiagramSpec（可版本化的图形 JSON 描述）只保留为内部建模、验证和稳定 ID（不会随重绘变化的对象标识）编辑辅助。对既有 DiagramSpec 可调用 `validate_diagram.py` 与 `patch_diagram.py`；`render_diagram.py` 只用于明确的兼容需求，不是新图默认后端，也不能在 Archify 失败后自动降级。

默认执行入口 `run_bundled_archify.py` 通过 Provider Hub 核对受管运行清单、安装回执、版本和入口身份，再调用 Archify 的公开命令行脚本。解析库 `bundled_archify_entrypoint.py` 不再作为可执行入口；其历史 `main` 依赖已退役的旧适配入口，禁止直接调用。当前链路不读取已退役的旧请求/结果格式，也不依赖旧调用链，不会在 DiagramSpec 与 Archify JSON 之间静默转换。

## 安装与范围

仓库检出和安装后的 Wizard 都默认从当前技能根目录的 `.wuyong-third-party/` 解析受管 Provider；`3rd-project/archify` 只是保留的审计快照，不是默认运行回退。受管清单、运行目录或回执不完整时立即阻断，不能改用其他候选掩盖损坏的安装。

绘图脚本和第三方引擎都不创建路径授权。调用前必须确认输入、输出、临时目录和可选仓库根属于当前任务范围。图形命令成功只证明产物处理完成，最终任务状态仍由 Wizard 的统一验证流程结合工程事实判断。
