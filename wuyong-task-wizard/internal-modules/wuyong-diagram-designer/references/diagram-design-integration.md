# Diagram Design 外部设计资源

默认安装的 `cathrynlavery/diagram-design` 为图形选型、布局、配色、字体和 HTML/SVG 设计提供参考。
固定版本与逐文件摘要以 `../templates/diagram-design-lock.json` 为准；上游原样安装到
`<skills-root>/.wuyong-diagram-design/<git_commit>/`，不进入公开 Skill Registry。

## 按需引用

仅在已经确认绘图意图后，通过本模块的脚本核对安装：

```bash
python3 <module-root>/scripts/diagram_design_resources.py --skills-root <effective-skills-root> --mode check
```

`effective-skills-root` 使用本次安装入口的技能根（通常为 `~/.agents/skills`，也可能是
`AISKILL_SKILLS_ROOT` 或 Codex 专用技能根）。链接安装时不能把解析后的源码父目录误认为安装根。
回执给出 `skill_file`、`references_directory` 和 `resource_root`。读取需要的
`references/style-guide.md`、对应的 `references/type-*.md`；涉及状态、约束或风险时再读
`references/semantic-patterns.md`。相对链接均以已核对的上游资源目录解析。

上游 Skill 是外部设计材料，不接管 Wizard 生命周期。其安装、自更新、首次品牌问询、网站采集、
共享 profile 写入和发布建议不产生授权。已知项目风格优先；无品牌要求时采用现有主题或合理默认值，
不增加固定确认。受管资源保持原样；需要定制时在当前任务允许的产物目录创建副本。

## 与 Archify 的关系

Diagram Design 提供设计参考；Archify 仍是新工程图的默认校验、渲染和交付引擎。
把适用的视觉规则映射到 Archify 支持的输入字段，不能捏造不支持的参数。
上游包含 45 类设计参考不代表本工程已实现这 45 类的自动生成、导入或导出。
用户明确要求直接 HTML/SVG 或上游导入、导出脚本时，需另行核对对应脚本、输入输出和依赖，
并以真实产物验证结果；不得在 Archify 失败后静默换后端。

检查缺失或摘要不匹配时如实报告外部设计资源不可用，不在绘图任务中联网补装，不把失败资源当成
可信引用。既有 Archify 能力仍可按原合同使用；任务明确要求 Diagram Design 时缺失项为未完成。

## 安装与更新

根安装器默认通过 Provider Manager 编排资源安装，随后执行五 Provider 与公开 Skills 的事务。
资源包使用独立的不可变目录和原子认领；如果后续 Provider 事务失败，已完整安装的资源会保留供重试。
单独 Wizard 安装同样安装该资源；显式跳过外部依赖时跳过。`plan`、`check` 不写入或联网。

离线安装把固定 ZIP 放到 `--offline-cache` 目录下，文件名为
`diagram-design-<git_commit>.zip`。此文件独立于五 Provider 的内容寻址缓存，不计入 Provider 缓存清单。
只有安装器可下载锁定归档；安装时不执行上游代码。普通任务不追随 main、不自更新。
升级须重新审计提交、许可证和文件摘要后更新 lock；旧目录不自动删除，卸载遇到未知或历史内容会保留。

标准 `uninstall.*` 会移除通过完整性与归属校验的当前资源目录；存在未知或历史内容时保留并报告。
