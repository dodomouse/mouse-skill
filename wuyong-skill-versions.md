# Wuyong Skill Versions

仓库管理的公开、可安装 `wuyong-*` Skill 版本事实源（同时支持 Codex、Claude Opus / Claude Code 与 Gemini / Antigravity）。每个 Skill 的调用语义由各自的 `skill.capability.json` 持有；内部 Module 单独登记，不进入公开清单。

`installable_skill_count` 与兼容字段 `discoverable_skill_count` 必须相等。

```json
{
  "discoverable_skill_count": 13,
  "installable_skill_count": 13,
  "internal_module_registry": "wuyong-task-wizard/internal-modules/registry.json",
  "public_entry": "wuyong-task-wizard",
  "registry_scope": "public_installable_skills",
  "schema_version": "2.0",
  "skills": [
    {
      "description": "吴勇工程任务的唯一公开入口；负责指令分析、风险与授权、按需运行时准入、确定性验证和结果报告。",
      "name": "wuyong-task-wizard",
      "path": "wuyong-task-wizard",
      "version": "4.42.0"
    },
    {
      "description": "当前工程项目恢复别名；只读校验 canonical snapshot，并归一化回 Wizard preflight。",
      "name": "wuyong-task-resume",
      "path": "wuyong-task-resume",
      "version": "0.6.1"
    },
    {
      "description": "确定性代码地图：维护代码结构、跨层影响、业务行为候选、稳定身份、新鲜度和可追溯运行结果。",
      "name": "wuyong-code-map",
      "path": "wuyong-code-map",
      "version": "1.8.2"
    },
    {
      "description": "软件架构能力：治理领域、限界上下文、模块边界、依赖规则、架构评审、ADR 与渐进式重构。",
      "name": "wuyong-architecture",
      "path": "wuyong-architecture",
      "version": "0.2.1"
    },
    {
      "description": "业务知识治理：建设、维护、晋升和投影可追溯的项目 Business Map，并负责正式代码业务关系的采用。",
      "name": "wuyong-business-map",
      "path": "wuyong-business-map",
      "version": "1.5.1"
    },
    {
      "description": "基于已有 Business Map 联网研究外部领域知识，生成离线 HTML Knowledge Site 与业务复核材料。",
      "name": "wuyong-business-knowledge",
      "path": "wuyong-business-knowledge",
      "version": "1.3.2"
    },
    {
      "description": "代码审查治理：维护 DELTA、FULL、TARGETED 审查运行、诚实覆盖率与可验证 Finding 合同。",
      "name": "wuyong-code-review",
      "path": "wuyong-code-review",
      "version": "0.1.1"
    },
    {
      "description": "用简明技术中文撰写或改写中文技术说明、操作步骤和接口文档，并用固定上游规则与词表做只读检查。",
      "name": "wuyong-simplified-technical-chinese",
      "path": "wuyong-simplified-technical-chinese",
      "version": "0.1.1"
    },
    {
      "description": "完整合入四个固定编辑技能的改写、标注、全文审读、前后检测与报告能力。",
      "name": "wuyong-less-ai-tone",
      "path": "wuyong-less-ai-tone",
      "version": "0.5.1"
    },
    {
      "name": "wuyong-image",
      "path": "wuyong-image",
      "version": "0.2.0",
      "description": "通过真实宿主或已授权后端生成和编辑图片，校验实际图像文件，不以提示词或占位图冒充。"
    },
    {
      "name": "wuyong-vedio",
      "path": "wuyong-vedio",
      "version": "0.6.0",
      "description": "一句话生成程序化动画与配音片、导出离线分镜工作台、双母带秒级重烧字幕与三轨配乐混音，支持分镜拟音、手持轨迹、影片分析、HyperFrames/Remotion 渲染及受控外置镜头插件。"
    },
    {
      "name": "wuyong-voice",
      "path": "wuyong-voice",
      "version": "0.3.1",
      "description": "通过本地 VoiceStudio 预检引擎与音色、逐句合成测时、一键词级对齐并标记超窗旁白，使用本地语音识别引擎转写 WAV，分轨交接旁白与拟音。"
    },
    {
      "description": "显式或复杂任务使用的 Managed Workflow modifier；按需生成 active-slice runtime contract。",
      "name": "wuyong-workflow-runtime",
      "path": "wuyong-workflow-runtime",
      "version": "3.7.4"
    }
  ],
  "updated_at": "2026-12-29"
}
```
