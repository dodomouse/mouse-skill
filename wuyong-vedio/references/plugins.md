# 外置确定性镜头插件（VHS / Manim / EffectCraft / Auto-Editor）

`V` 为 `media.py` 的绝对路径。所有插件均为**可选外置能力**：本机未安装对应二进制时，各自 `*-doctor` 返回 `status: "unavailable"` 且退出码为 `2`，不影响原生 FFmpeg、`HyperFrames` 或 `Remotion` 主流程。所有输入输出限制在工作区相对路径，禁止符号链接、越界或执行任意未受控脚本/命令。

## 1. 终端 CLI 演示镜头（VHS）

适合录制命令行工具演示。采用受控 JSON 规格生成零外部命令执行的模拟 REPL 与 `.tape`，由 `charmbracelet/vhs` 渲染为 `shot.mp4` 并登记入 `assets.json`（`source: "local-vhs"`），可直接作为 `audio_first` 的 `stock_video` 镜头引用。可通过环境变量 `WUYONG_VHS_BIN` 指定可执行文件绝对路径。

```bash
python3 "$V" vhs-doctor
python3 "$V" render-vhs cli_spec.json cli_shot --id cli_demo
```

`cli_spec.json` 示例：

```json
{
  "schema_version": 1,
  "plugin": "vhs",
  "width": 1280,
  "height": 720,
  "fps": 30,
  "theme": "Catppuccin Mocha",
  "steps": [
    {"command": "pocket-tts generate --text hello", "output_lines": ["Saved hello.wav (0.42s)"], "pause_ms": 600}
  ]
}
```

## 2. 数学推演与系统流程动画镜头（Manim Community）

仅允许执行随包受控模板（`formula_steps`、`pipeline_flow`、`chart_race`），在清洁临时 `HOME`/`TMPDIR` 中调用 `manim render`，校验模板执行标记、分辨率、单调 PTS 与非黑帧后发布 `shot.mp4`、`assets.json` 与首中尾抽帧。可通过 `WUYONG_MANIM_BIN` 指定二进制。

```bash
python3 "$V" manim-doctor
python3 "$V" render-manim flow_spec.json flow_shot --id arch_flow
```

`flow_spec.json` 示例：

```json
{
  "schema_version": 1,
  "plugin": "manim",
  "template": "pipeline_flow",
  "width": 1280,
  "height": 720,
  "fps": 30,
  "title": "Audio-First Synthesis Pipeline",
  "stages": [
    {"id": "validate", "label": "Validate", "detail": "storyboard.json"},
    {"id": "voice", "label": "Batch TTS", "detail": "takes.json"},
    {"id": "compose", "label": "Compose", "detail": "48kHz + SFX"}
  ]
}
```

## 3. 轻量特效字卡镜头（EffectCraft CLI）

调用本机 `effectcraft-cli render`（macOS 可通过 `brew install effectcraft-cli` 安装，或用 `WUYONG_EFFECTCRAFT_BIN` 指定）无头渲染受控 `.ecproj` 预设（`neon_title`、`film_grain_card`、`handwritten_callout`），禁用任意表达式与进程桥接。

```bash
python3 "$V" effectcraft-doctor
python3 "$V" render-effectcraft fx_spec.json fx_shot --id opening_fx
```

## 4. 原片分析前静音/静止粗剪（Auto-Editor）

先按[剪辑复核](direction.md)记录原片时码与拟删内容，粗剪后核听切口。针对含大量停顿的录屏或口播原片，在 `analyze` 或 `video_first` 配音前用有界数值阈值执行自动粗剪（禁止传入任意表达式字符串），输出新视频、前后帧数/时长回执与 `assets.json`。

```bash
python3 "$V" auto-editor-doctor
python3 "$V" rough-cut raw_recording.mp4 trimmed --id clean_src --audio-threshold 0.03 --margin-ms 200
```
