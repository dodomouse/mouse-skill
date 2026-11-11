---
name: wuyong-answer-html
description: 把技术解释、对比或分析生成可离线打开的 HTML 页面；默认输出到当前工作目录 output，显式路径优先。
---

# Wuyong Answer HTML

使用固定版本的 answer-me-with-html 渲染器，把扩展 Markdown 草稿生成独立 HTML；运行只需 Node.js 20+，无需 npm 安装。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, stronger-successor-models]
weak_model_compatibility: best-effort
```

## 入口与边界

显式调用、用户要求 HTML 解释页或希望把技术解释/对比/分析保存为离线 HTML 时使用。
普通聊天、纯文本请求、既有网站开发和单独图片生成不触发。
直接调用归一化为 `task-wizard+route_modifier=answer-html`；在已有 Wizard 会话内复用 Scope、Policy 与 Verification Gate，不创建第二套生命周期。

下文 `<skill-dir>` 指本文件所在的真实目录；从用户任务的工作目录运行，不能先切换到 skill 目录。
必填输入是用户要求解释的内容或已有草稿；语言沿用用户请求。默认输出为调用时工作目录下的 `output/`，脚本自动创建目录并生成唯一 HTML 文件名。

- 用户指定文件：`--out` / `-o` / `--output <file>`；指定目录：`--output-dir <dir>`。相对路径相对于调用时工作目录，绝对路径保持原意；显式输出优先于默认目录。
- `patch <page.html>` 原位修改已有页面，不另存到默认目录。
- 设置与运行状态放在输出文件旁的 `.wuyong-answer-html/`；`config` 使用当前 `output/.wuyong-answer-html/`。适配器不使用上游默认 home，也不运行自动联网升级检查。
- 默认不打开浏览器；用户需要预览时可加 `--open`。视频默认 `--voice off`；外部语音、付费或凭据使用必须来自当前任务授权。
- `export` 的 `--pdf` 与 `--png` 接受显式输出路径；主题、配置与本地服务可用 `--output-dir` 选择当前任务状态目录。运行临时文件也隔离在该目录内，不扫描上游全局临时材料。
- 不把 secret、token 或私有会话信息写进草稿或 HTML。页面内嵌草稿，分享页面也会分享其中内容。

## 生成与修改

由模型撰写事实与内容，模板、布局、主题、组件交给 CLI。先按需要运行 `help format`、`list`、`help <component>` 读取精确语法；无需读取上游全量说明。

````bash
node "<skill-dir>/scripts/am.mjs" render - <<'AM_EOF'
---
title: 方案说明
lang: zh
template: doc
---
## 核心结论
这里写有依据的结论。

## 取舍
这里写适用条件与限制。
AM_EOF
````

默认 `sheet` 适合总览，`doc` 适合连续阅读；主题 `auto` 随内容选择。需要图形时用 `flow`、`sequence`、`state`、`class`、`api`、`tree`、`timeline` 等组件，语法以 `help` 为准；不要为普通解释页另写布局引擎。

```bash
node "<skill-dir>/scripts/am.mjs" render draft.md --out "reports/方案.html"
node "<skill-dir>/scripts/am.mjs" render draft.md --output-dir "reports"
node "<skill-dir>/scripts/am.mjs" patch "reports/方案.html" --panel "核心结论" --from replacement.md
```

`video` 的草稿格式用 `help video` 查询。`--audio-map <JSON>` 使用已有本地音频，映射文件中的相对音频路径以该文件目录为基准；与显式 `--voice` 互斥。新视频和已有视频的 `patch` 未提供二者时都强制关闭语音，避免继承页面或配置后使用外部服务。已有系统声音可显式选择 `--voice system`。

```bash
node "<skill-dir>/scripts/am.mjs" export "reports/方案.html" --pdf "reports/方案.pdf" --png "reports/png"
node "<skill-dir>/scripts/am.mjs" theme check paper --output-dir "output/theme-review"
node "<skill-dir>/scripts/am.mjs" video video.md --audio-map audio/lines.json --out "output/video.html"
node "<skill-dir>/scripts/am.mjs" video video.md --webm --out "output/video.html"
```

PDF/PNG 需要已有 Chrome、Chromium 或 Edge，可通过 `AM_CHROME` 指向现有程序；不自动下载浏览器。MP4 还需要 Node.js 22+ 与 ffmpeg；WebM 需要 Node.js 22+ 与 Chrome。依赖缺失时保留真实错误和已生成的播放器页面，导出状态为 `unverified` 或 `partial`，不能把 HTML 成功当视频成功。`theme check` 调用真实主题校验，成功时生成明暗两份组件样张；无效颜色或缺失变量会返回非零退出码。

配置使用 `config`；`theme list` 查看本地主题。用户明确要求本地预览服务时可运行 `serve --port <端口>`，只监听 loopback，使用任务内状态，不读取自定义 secret-file。`clean --dry-run` 仅报告当前任务目录的候选。实际清理、主题删除或远端安装/更新、外网服务和 `auto/elevenlabs/local` 语音由 CLI 阻断，须由持有可信 Policy 授权上下文的宿主另行执行；命令参数或 JSON 不能制造授权。内部自动升级始终关闭，升级走仓库维护入口。

## 验证与交付

读取退出码与 `✓ <absolute path>`，确认实际文件存在、非空且含用户要求内容；报错按真实行号修复，不能用进程成功替代内容核对。STE 或组件 warnings 应检查并如实报告，禁止声称未执行的浏览器/视频检查已通过。失败输出 `blocked` / `partial`，未执行的验收输出 `unverified`。

交付一段结论和生成文件的 Markdown 链接，链接使用绝对本地路径；无需粘贴 HTML 全文。
最低安装自检：`python3 <skill-dir>/scripts/selftest.py`，验证默认/显式路径、真实渲染、局部修改、主题样张、音频映射、导出失败传播和高风险边界。维护时还要核对固定上游完整性。

## 维护

升级、来源/许可证核对或安装排障时，按 [Context Pointer](../registry/context-pointers.json) 的 `load_when` 读取 [upstream.md](references/upstream.md)。普通页面生成不加载维护材料。上游源码保持原样，路径与调用策略只在本地适配器维护。行为改进和使用指标均为 `not_measured`，不推测收益。
