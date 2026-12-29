# Wuyong Skill Map

<!-- GENERATED PROJECTION: scripts/build_skill_map.py --write -->
<!-- source_of_truth: wuyong-skill-versions.md -->
<!-- source_of_truth: wuyong-task-wizard/internal-modules/registry.json -->

本页是公开 Skill 与内部 Module 注册表的精简投影，不承载字段级运行合同。

## Public/installable Skills (13)

| Skill | 用途 |
| --- | --- |
| `wuyong-task-wizard` | 吴勇工程任务的唯一公开入口；负责指令分析、风险与授权、按需运行时准入、确定性验证和结果报告。 |
| `wuyong-task-resume` | 当前工程项目恢复别名；只读校验 canonical snapshot，并归一化回 Wizard preflight。 |
| `wuyong-code-map` | 确定性代码地图：维护代码结构、跨层影响、业务行为候选、稳定身份、新鲜度和可追溯运行结果。 |
| `wuyong-architecture` | 软件架构能力：治理领域、限界上下文、模块边界、依赖规则、架构评审、ADR 与渐进式重构。 |
| `wuyong-business-map` | 业务知识治理：建设、维护、晋升和投影可追溯的项目 Business Map，并负责正式代码业务关系的采用。 |
| `wuyong-business-knowledge` | 基于已有 Business Map 联网研究外部领域知识，生成离线 HTML Knowledge Site 与业务复核材料。 |
| `wuyong-code-review` | 代码审查治理：维护 DELTA、FULL、TARGETED 审查运行、诚实覆盖率与可验证 Finding 合同。 |
| `wuyong-simplified-technical-chinese` | 用简明技术中文撰写或改写中文技术说明、操作步骤和接口文档，并用固定上游规则与词表做只读检查。 |
| `wuyong-less-ai-tone` | 完整合入四个固定编辑技能的改写、标注、全文审读、前后检测与报告能力。 |
| `wuyong-image` | 通过真实宿主或已授权后端生成和编辑图片，校验实际图像文件，不以提示词或占位图冒充。 |
| `wuyong-vedio` | 一句话生成程序化动画与配音片、导出离线分镜工作台、双母带秒级重烧字幕与三轨配乐混音，支持分镜拟音、手持轨迹、影片分析、HyperFrames/Remotion 渲染及受控外置镜头插件。 |
| `wuyong-voice` | 通过本地 VoiceStudio 预检引擎与音色、逐句合成测时、一键词级对齐并标记超窗旁白，使用本地语音识别引擎转写 WAV，分轨交接旁白与拟音。 |
| `wuyong-workflow-runtime` | 显式或复杂任务使用的 Managed Workflow modifier；按需生成 active-slice runtime contract。 |

用户任务仍从 Wizard 进入；本表表示可安装清单，模型发现与直接调用规则由能力注册表表达。

## Registered internal modules (7)

| Module | 加载职责 |
| --- | --- |
| `wuyong-diagram-designer` | `communication-artifact` |
| `wuyong-policy-enforcer` | `internal-support` |
| `wuyong-verification-gate` | `internal-support` |
| `wuyong-task-context` | `execution-mode` |
| `wuyong-task-init` | `project-initialization` |
| `wuyong-artifact-provenance` | `internal-support` |
| `wuyong-skill-maintenance` | `audit` |

普通直接执行不加载内部 Module；Scope Lock、测试结果记录、Foundation 与 Execution Adapter 不是注册 Module。

## Legacy normalization

退役调用名只由 `wuyong-task-wizard/internal-modules/legacy-invocation-map.json` 归一化，不对应可安装目录或注册项。

一致性验证：

```bash
python3 scripts/build_skill_map.py --check
python3 scripts/run_skill_map_consistency_selftest.py.source
python3 scripts/validate_internal_modules.py
python3 scripts/wuyong_skill_versions.py verify
```
