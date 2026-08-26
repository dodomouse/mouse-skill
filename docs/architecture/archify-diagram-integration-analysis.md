# Archify 固定运行来源：架构决策

状态：2026-08-21 当前决定。

本文件说明外部 Archify 旧集成退役之后，mouse-skill 如何以更小的边界保存、安装和解析
Archify 2.15.0。精确上游身份和逐文件完整性清单以 `3rd-project/archify.upstream.json` 为准。

## 1. 历史边界

远端基线曾退役旧 Archify 集成，删除了外部提供方登记、启动桥接（activation bridge）、门面与
适配器（facade/adapter）、类型化中间表示请求结果合同、端到端运行器和 Wave D 交付材料。接入前
已有的 `wuyong-diagram-designer` 当时恢复为仓内 DiagramSpec（图形规格）校验、标准库 SVG/HTML
渲染和按稳定 ID 修改能力；这是 Diagram Designer 0.5 与 Wizard 4.16.0 的历史事实。

本轮没有恢复上述旧合同。新增范围仅包括：

- 一份可独立更新、由完整清单约束的 Archify 源码快照；
- 一个作为新图默认绘制与交付入口的 `run_bundled_archify.py`，以及供它复用的运行位置解析器；
- 一个随 Wizard 安装隐藏配套副本的安装器；
- 对应的跨平台安装接线和专项测试。

当前 Diagram Designer 0.6 与 Wizard 4.17.0 不再把本地渲染和 Archify 作为两条并列绘制路径。
明确绘图意图命中后，`run_bundled_archify.py` 默认验证并调用 Archify；DiagramSpec 校验、按稳定
ID 修改和旧本地渲染器文件只保留为内部检查或明确兼容工具。固定快照不会把上游 `SKILL.md`
变成公开 Skill，也不会重新引入已经删除的旧调用协议。

## 2. 固定快照

| 项目 | 当前值 |
| --- | --- |
| 上游仓库 | `tt-a1i/archify` |
| 默认分支 | `main` |
| 固定提交 | `98648ce928d2bda5516ec85b699e0b1ae8530885` |
| Git 树 | `3d189e19a6a80c310fe21341cd21ab95b2ca4c76` |
| 软件包版本 | `2.15.0` |
| 文件数 | 432 |
| 文件总字节数 | 36,328,224 |
| 运行要求 | Node.js 18 或更高版本 |
| 许可证 | MIT License（MIT 开源许可证） |

快照位于 `3rd-project/archify`，不包含上游 `.git` 元数据。`archify.upstream.json` 固定上游提交、
Git 树、软件包身份、命令入口和每个文件的大小与 SHA-256（文件内容摘要）。根许可证及软件包中的
许可证文件均保留上游原文。

快照是受校验的第三方运行来源，不是 mouse-skill 自行维护的 Archify 分叉。正常开发不得直接修改
快照内容；更新必须重新取得上游完整提交并生成一份闭合的新清单。

## 3. 默认运行与位置解析

`run_bundled_archify.py` 是新图默认绘制与交付入口。显式可执行文件路径（executable）、
`ARCHIFY_BIN` 或 `ARCHIFY_ROOT` 配置优先；没有显式配置时，它复用内部解析库
`bundled_archify_entrypoint.py`，依次检查：

1. 仓库中的 `3rd-project/archify` 与相邻清单；
2. 实际 Wizard Skill 根目录中的 `.wuyong-third-party/archify` 与安装清单；
3. 只有前两个候选都完全不存在时，才继续查找命令搜索路径（`PATH`）中的 Archify。

每个内置候选的目录与清单必须同时存在。只出现一项代表快照或安装不完整，解析立即失败，不会
静默改用后续候选。完整候选按顺序验证，首个有效候选被选用；内容、固定提交、Git 树、软件包名称、
版本或安全命令入口不匹配时明确失败。

验证成功后，默认入口以参数列表启动 Node.js 和 Archify 的公开命令入口。它不导入上游内部模块，
不执行软件包外的 `bin` 路径，也不把当前开发机绝对路径写入安装合同。

## 4. 安装方式

Wizard 的 Windows、Linux 和 macOS 安装器都会调用 `install_archify_companion.py`：

该安装器以 `install_archify_companion.py.source` 为维护事实源，并通过仓库内固定同步入口生成运行投影；
安装器启动时只检查一致性，不会在安装过程中自行改写运行投影。

- `repo` scope 只使用仓库快照，不向仓库写入配套副本；
- `user` 与 `codex-home` scope 将经校验内容安装到实际 Skill 根目录的
  `.wuyong-third-party/archify`；
- 允许链接时可创建指向固定快照的目录符号链接；链接不可用时改用经过完整复制后复验的副本；
- 已有、仍与同一快照一致的受管目标可重复安装，不会因重复调用产生第二份运行位置；
- 不符合受管安装合同的既有目标不会被静默覆盖。

在该 Archify 集成快照中，配套副本不计作公开 Skill；当前公开 Registry 后续因 Architecture 增至
7 个，注册内部 Module 仍为 8 个。

## 5. 职责划分

| 能力 | 责任方 |
| --- | --- |
| 判断是否需要绘图、任务授权和最终验收 | Wizard 与 Verification Gate |
| 新图默认绘制与交付 | `run_bundled_archify.py` 调用的 Archify |
| 既有 DiagramSpec 校验、按稳定 ID 修改和明确兼容渲染 | Diagram Designer 的内部工具 |
| 固定快照身份、内容和命令入口校验 | 快照更新器、安装器与运行位置解析器 |
| 图形模型、布局、连线、渲染和公开命令行接口行为 | Archify 上游实现 |
| 用户指定的显式 Archify 位置 | 当前调用方配置 |

Archify 命令成功只表示该命令完成其自身检查，不证明图中的业务或代码事实正确，也不自动表示整个
任务完成。本地 Diagram Designer 的检查结果具有同样边界。

## 6. 更新流程

只读检查上游是否变化：

```powershell
py -3 scripts\update_archify_snapshot.py check-upstream --ref main --format json
```

审查目标提交后，以完整提交号同步：

```powershell
py -3 scripts\update_archify_snapshot.py sync --ref <40位提交号> --format json
```

同步过程必须拒绝提交号或 Git 树不匹配、路径逃逸、链接或目录联接、大小超限、文件数量超限、
Windows 大小写或保留名称冲突，以及软件包名称、版本或命令入口不符合合同的上游内容。更新完成后
仍需运行快照验证、运行位置专项测试和平台安装测试。

## 7. 当前限制

- Archify 2.15.0 需要 Node.js 18 或更高版本。
- `visual-check` 需要可用的 Chrome 或 Chromium；缺少浏览器时不能把视觉检查记为成功。
- 2.15.0 没有可由本轮运行位置解析器承诺的无界面 SVG/PNG 导出命令；交互查看器中的导出能力不能
  冒充自动化交付合同。
- 当前 Windows 主机没有权限执行配套副本的真实目录符号链接专项场景，复制安装与复制回退已经
  验证；Linux/macOS 安装行为仍需在对应原生系统复验。
- 固定快照会增加约 36.3 MB 的仓库和安装占用；联网更新仍依赖上游仓库可用。
