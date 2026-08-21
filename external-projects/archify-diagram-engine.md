# Archify 固定快照关系

Archify 是独立维护的第三方图形引擎。mouse-skill 保存一份固定、可校验、可单独更新的完整工作树，
并可随 Wizard 安装隐藏配套副本。这个关系不同于已经退役的外部 Archify 适配器与门面
（adapter/facade）集成。

## 当前固定版本

- 上游项目：[tt-a1i/archify](https://github.com/tt-a1i/archify)
- 默认分支：`main`
- 固定提交：`98648ce928d2bda5516ec85b699e0b1ae8530885`
- Git 树：`3d189e19a6a80c310fe21341cd21ab95b2ca4c76`
- 软件包版本：`2.15.0`
- 运行要求：Node.js 18 或更高版本
- 许可证：MIT License（MIT 开源许可证）
- 快照目录：`3rd-project/archify`
- 完整性清单：`3rd-project/archify.upstream.json`

快照包含 432 个文件，共 36,328,224 字节，不包含上游 `.git` 元数据。上游许可证、软件包文件、
文档、测试和 `SKILL.md` 按固定提交保留；其中 `SKILL.md` 不注册为 mouse-skill 的公开入口。

## 当前使用方式

`run_bundled_archify.py` 是 Diagram Designer 新图默认绘制与交付入口。它验证并启动 Archify 的
公开命令行接口（CLI）；DiagramSpec（图形规格）校验、按稳定 ID 修改和旧本地渲染器文件只保留
为内部检查或明确兼容工具，不是并列绘制路径，也不能在 Archify 已经开始执行后接管失败：

1. 调用方显式配置的可执行文件或根目录优先；
2. 未显式配置时，入口复用 `bundled_archify_entrypoint.py` 的内部解析函数，依次验证仓库快照和
   随 Wizard 安装的配套副本；
3. 两个内置候选都完全不存在时才继续查找命令搜索路径（`PATH`）。

内置候选的目录与清单必须成对存在，并通过完整文件集合、内容摘要、固定提交、Git 树、软件包名称、
版本及命令入口检查。运行时不导入或修改 Archify 内部模块，也不恢复已经退役的 activation bridge、
旧 adapter/facade 或旧请求结果合同。

## 安装和更新

Windows、Linux 和 macOS 的 Wizard 安装器会把经校验的配套副本放入实际 Skill 根目录下的
`.wuyong-third-party/archify`。`repo` scope 不创建该副本；`user` 与 `codex-home` scope 可使用目录
符号链接，无法创建链接时使用完整复制并在完成后复验。

只读检查上游：

```powershell
py -3 scripts\update_archify_snapshot.py check-upstream --ref main --format json
```

同步经过审查的完整提交：

```powershell
py -3 scripts\update_archify_snapshot.py sync --ref <40位提交号> --format json
```

更新时不得直接修改快照中的单个文件。新提交必须整体通过路径、链接、大小、文件数量、Windows
路径兼容、软件包身份和命令入口检查，并生成一份新的闭合清单。

## 边界与限制

- Archify 配套副本不是公开 Skill；公开 Skill 仍为 6 个，注册内部 Module 仍为 8 个。
- Archify 的命令结果只说明对应图形操作，不决定整个 mouse-skill 任务是否完成。
- `visual-check` 需要 Chrome 或 Chromium；缺少浏览器时不能记为成功。
- Archify 2.15.0 的交互查看器可以导出多种格式，但本轮运行位置解析器不声明不存在的无界面
  SVG/PNG 导出命令。
- 当前实现固定的是上游原样快照；任何本地补丁都需要另行决定版本和维护责任，不能混入更新流程。
