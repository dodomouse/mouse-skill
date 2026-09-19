# Natural Prose runtime

Wizard 所有的未注册 Python 标准库工具，只有文章生成／润色／去 AI 味任务按
[`natural-prose.md`](../../references/natural-prose.md) 使用。它不拥有 Skill、Module、独立版本、任务生命周期或完成权限。

`natural_prose.py check` 报告中文表达聚集，`compare` 比较修订前后按顺序出现的保护文本。两者只读，stdout 为
JSON（可选 `--format text`）；文件或 stdin 的单个输入上限 512 KiB，最多显示 100 项发现，`shown/total/truncated`
明确报告截断。字符位置按原始 Unicode 文本计算，不按 UTF-8 字节；读取保留 CRLF。

`--protect-file` 是 UTF-8 JSON 字符串数组，最多 100 项，每项必须非空且在原稿中出现。它适合用户指定的
逐字事实或限定，不是自动生成的事实证明。对不存在的保护项返回输入错误；候选稿删改保护项返回保护失败。

默认保护包括 Markdown 代码、块引用（含 lazy continuation）、引用文本、链接／引用定义、裸 URL、
数字引用标记、数字／日期／版本／单位及高置信度 ASCII 标识符。已知机器验证状态所在行也保留。
不推断所有中文名称、语义事实或论证关系，不承诺解析任意 HTML。未闭合代码围栏继承来源的保守扫描行为，
不会把余下全文视为代码；检查报告显式给出格式警告，此时不能按提示自动改写。

## 来源与适配

提炼自用户指定的 mouse-writer：

- Git revision：`5645bc81e5abe27fe55088bfcda9081f6f4ec72d`。
- `src/mouse_writer/workbench_v2/checkers.py`：中文自然表达模式、阈值、Markdown 保护与词法锚点。
- 上述来源文件 SHA-256：`8c14627fff683690515f057eced3cdcfe6c274f5da3a71fb173706694a2a72ab`。
- `src/mouse_writer/workbench_v2/resources/prompts/factual-authoring.md`：按段落主旨重写、风格与事实分离、
  不捏造经历、不全局禁止词语与标点；按 Wizard 场景改写为条件 reference。

`naturalness_rules.py` 保留相关规则，不依赖原工程路径、Pydantic、候选稿 schema、SQLite、外部模型或网络。
去掉了将“无法帮助／不能提供”视为文风残留的规则，以免把必要的安全边界当作应删内容。
适配增加文体选项、编号步骤排除、输入／输出预算、显式事实段、顺序保护对比、常见中文单位以及机器验证状态保护；
补齐文末 shortcut reference 保护，未闭合围栏扫描显式给出格式警告，修订对比冻结其余字节。
原工作台的事实注解和来源绑定未迁入，轻工具不得声称与其语义保护等价。

退出码：`check` 的 0 只表示扫描完成；`compare` 的 0 仅证明有限字面保护、1 表示保护变化；2 表示输入错误。
表达提示从不作为文章质量或整项任务完成的门禁。真实写作质量增益仍需前后样本与用户评价。

运行 `python3 selftest.py` 验证行为；复制该目录到任意路径后可独立运行，无需重新安装依赖。
