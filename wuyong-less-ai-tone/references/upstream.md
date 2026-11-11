# 来源与适配

## 安装与测试入口

独立安装入口为 `scripts/install.ps1`、`scripts/install.sh`，平台实现位于 `scripts/windows/`、
`scripts/linux/` 和 `scripts/macos/`；仅在用户明确要求安装或升级时运行，不随普通文字输出执行。
安装完整携带本技能及固定外部材料，不运行上游安装器。实际安装位置和范围以入口参数为准。
安装器支持 `--scope user|codex-home`、`--copy` 和 `--dry-run`；最后一项只预览目标，不写入安装目录。
平台自测入口为同目录的 `self-test.ps1`、`self-test.sh`，汇总本地、Lieflat、英文和来源包四套测试，保留失败和跳过状态。

## 三份完整编辑操作

以下项目按固定版本完整合入所需指令、规则、样例与代码，保留各自 MIT 许可证和署名。
非发现目录 `scripts/vendor/<source-id>/` 中的 `upstream-skill.md` 保留原始指令字节；
`source.bundle.json` 记录原路径、运行路径与摘要，不注册上游公开 Skill。插件、安装器和订阅模型评测不执行。
`zh_operations.py`、`en_operations.py` 实际加载完整资源，`prose_pipeline.py` 执行宿主模型阶段，
必须交付真实改稿／标注／审稿；代码不能把 `prepare` 或正则扫描当作已执行改写。

| 来源 | 固定身份 | 本地用途 |
| --- | --- | --- |
| [MrGeDiao/shuorenhua](https://github.com/MrGeDiao/shuorenhua/tree/39809cea2d8c006ff590ae7168ba0e9ed4565143) | 2.7.0，`39809cea2d8c006ff590ae7168ba0e9ed4565143` | 完整改写／标注、可撤销修订清单、scope／intensity／source-policy、作者语气与事实边界 |
| [blader/humanizer](https://github.com/blader/humanizer/tree/b48c832f0f809c1b5658edbb838c2521b72f2413) | 4.0.0，`b48c832f0f809c1b5658edbb838c2521b72f2413` | 26 类全文审读、实际初稿、残留与事实丢增复读、定稿及原输出模式 |
| [op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh/tree/f4518a8eab97b8bfebc66a89d34320a89bef6930) | 修订 2026-09-23，`f4518a8eab97b8bfebc66a89d34320a89bef6930` | 31 项中文编辑检查、实际改稿／复读和原结构保护代码 |

来源路径、审阅摘要及本地许可证位置由 `../guides.lock.json` 保存，完整运行资源以各 `source.bundle.json` 固定。
`scripts/guide_sources.py verify` 只核对安装包内的来源记录和许可文件，不联网，不能据此宣称远端仍是最新版本，
也不能证明语义编辑正确或上游研究收益已经复现。实际操作由各 operations 自测和宿主原生编辑样例另行验收。
需要更新时，维护者重新审阅明确提交并同步身份、摘要、采用说明及版权记录；不得隐式追随远端分支。
正式入口为 `python3 scripts/update_less_ai_tone_snapshot.py sync-guides --shuorenhua-source-root <checkout> --humanizer-source-root <checkout>`，
从两份本地 Git 对象读取固定提交，不访问网络。`verify-guides` 核对完整安装资源与固定映射。
Shuorenhua 的新增修订模式保留完整 `revision.md`；只有用户明确要求时启用，普通去 AI 味不自动启用。
Humanizer 4.0.0 的文件模式要求重新读取当前文件、逐节审阅并报告未覆盖部分；宿主负责真实文件读取，
JSON 输入和结果校验不能证明整个磁盘文件都已审阅。本地仍不允许添加来源或用户未给出的事实。

新增 MIT 材料不改变下述 Lieflat 资源的 CC BY-NC 4.0 许可。各材料分别保留自己的许可范围。

`wuyong-less-ai-tone` 维护从 mouse-writer 提炼的自然表达规则和 Python 标准库工具，
并通过本地只读适配器按需使用固定的 Lieflat 检查器。两种来源的研究与验证边界分别记录。
文章生成／润色／去 AI 味任务按 [`natural-prose.md`](natural-prose.md) 使用，
同名根 Skill 独立安装与版本管理，任务生命周期和完成权限仍属于 Wizard。

`natural_prose.py check` 报告中英文表达候选，`compare` 比较修订前后按顺序出现的保护文本。两者只读，stdout 为
JSON（可选 `--format text`）；文件或 stdin 的单个输入上限 512 KiB，最多显示 100 项发现，`shown/total/truncated`
明确报告截断。字符位置按原始 Unicode 文本计算，不按 UTF-8 字节；读取保留 CRLF。

`--protect-file` 是 UTF-8 JSON 字符串数组，最多 100 项，每项必须非空且在原稿中出现。它适合用户指定的
逐字事实或限定，不是自动生成的事实证明。对不存在的保护项返回输入错误；候选稿删改保护项返回保护失败。

默认保护包括 Markdown 代码、块引用（含 lazy continuation）、引用文本、链接／引用定义、裸 URL、
数字引用标记、数字／日期／版本／单位及高置信度 ASCII 标识符。已知机器验证状态所在行也保留。
补充编辑材料接入后，有限的数值比较符、字面数量限定、计数单位和闭合文首元数据映射也纳入保护。
不推断所有中文名称、语义事实或论证关系，不承诺解析任意 HTML。未闭合代码围栏继承来源的保守扫描行为，
不会把余下全文视为代码；检查报告显式给出格式警告，此时不能按提示自动改写。

## Mouse-writer 来源与适配

提炼自用户指定的 mouse-writer：

- Git revision：`5645bc81e5abe27fe55088bfcda9081f6f4ec72d`。
- `src/mouse_writer/workbench_v2/checkers.py`：中文自然表达模式、阈值、Markdown 保护与词法锚点。
- 上述来源文件的 LF-normalized UTF-8 逻辑源码 SHA-256：
  `8c14627fff683690515f057eced3cdcfe6c274f5da3a71fb173706694a2a72ab`。
  本次用 `SourceFileLoader.get_source()` 复核，摘要不代表平台原始换行或保护字节。
- `src/mouse_writer/workbench_v2/resources/prompts/factual-authoring.md`：按段落主旨重写、风格与事实分离、
  不捏造经历、不全局禁止词语与标点；按 Wizard 场景改写为条件 reference。

本次抽取沿用仓库此前的相同 V2 来源，并把原 Wizard 内部工具迁入独立 Skill。
旧 `reviewers/naturalness_rewriter.py` 的全局替换和整句删除不迁入：它们可能删去事实、限定与必要说明。
改写由当前模型按上下文执行，只读工具提供有限规则提示与候选稿保护。

`naturalness_rules.py` 保留相关规则，不依赖原工程路径、Pydantic、候选稿 schema、SQLite、外部模型或网络。
去掉了将“无法帮助／不能提供”视为文风残留的规则，以免把必要的安全边界当作应删内容。
适配增加文体选项、编号步骤排除、输入／输出预算、显式事实段、顺序保护对比、常见中文单位以及机器验证状态保护；
补齐文末 shortcut reference 保护，未闭合围栏扫描显式给出格式警告，修订对比冻结其余字节。
原工作台的事实注解和来源绑定未迁入，轻工具不得声称与其语义保护等价。

退出码：`check` 的 0 只表示扫描完成；`compare` 的 0 仅证明有限字面保护、1 表示保护变化；2 表示输入错误。
表达提示从不作为文章质量或整项任务完成的门禁。真实写作质量增益仍需前后样本与用户评价。

运行 `python3 <skill-root>/scripts/selftest.py` 验证行为；复制完整 Skill 或 `scripts/` 后可离线运行，
无需原工程路径或重新安装依赖。来源工程只在维护时只读核对，运行时从不读取它。

## Lieflat 固定来源

- 项目：[lieflat-less-ai-tone](https://github.com/larashero3-dotcom/lieflat-less-ai-tone)。
- 固定提交：`53160078a04926d98de57a233549612d1b89bdc9`。
- 作者署名：`Copyright (c) 2026 shiujan`；许可证为 CC BY-NC 4.0，原文保存在
  [`scripts/vendor/lieflat-less-ai-tone/LICENSE`](../scripts/vendor/lieflat-less-ai-tone/LICENSE)。
- 完整必要指令、DETECT、判据、`detect.py`、`report.py`、三份显式研究脚本与许可
  位于 `scripts/vendor/lieflat-less-ai-tone/`；来源路径与摘要由 `upstream.lock.json` 和 `source.bundle.json` 固定。
  上游代码保持原样，本地边界和输出适配放在 `scripts/lieflat_check.py`。
- 上游指令改名后完整进入运行包，由 `lieflat_operations.py` 实际加载；原检测器与报告器由代码实际调用。
  研究比较只在明确研究请求时运行，不携带用户语料或静默批量扫描；外部确认生命周期不接管 Wizard。

[Lieflat 适配规则](lieflat-integration.md) 是本地原创摘要与采用决定，未把上游 Skill 改名复制。
对上游材料的分发和改作保留署名、许可证及非商业使用限制，不将其视为本地原创代码的许可替代。
上游语料规模、显著性和效果量未在本仓库独立复现，不作为本地质量、作者身份或行为收益的已验证证据。

运行 `python3 scripts/update_less_ai_tone_snapshot.py verify` 核验固定来源；
`python3 <skill-root>/scripts/lieflat_selftest.py` 验证本地单篇预算、离线只读和候选边界。
前者只证明来源完整性，后者只证明已运行的工具合同，均不证明上游研究结论或主观文风收益。
