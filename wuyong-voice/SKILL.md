---
name: wuyong-voice
description: 使用本机 VoiceStudio 合成配音、逐句测时或转写 WAV。给已有视频配音时与 wuyong-vedio 协作。仅写台词、选型或开发接口时不触发。
---

# Wuyong Voice

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

Codex、Gemini 与 Claude 使用同一入口 `scripts/voice.py`。直接调用归入
`task-wizard+route_modifier=voice`，沿用当前任务的权限和验证范围。
以下命令中的 `<skill-root>` 替换为本文件所在目录，工作目录保持在用户授权的工程。

## 检查与启动

```bash
python3 <skill-root>/scripts/voice.py doctor
```

检查固定源码、隔离运行环境和本地 HTTP 服务。`synthesize`、`batch` 和 `align-takes` 可加
`--auto-serve` 复用本地服务，连接被拒绝时临时离线启动。按回执的 `auto_served` 核对启动情况。
缺少服务、中文前端、ASR 权重或音色时，按 `registry/context-pointers.json` 的 `load_when`
查看[本地安装与模型说明](references/runtime.md)。只在已获授权时安装或下载。
仅连接回环地址，禁止将文稿或声音上传。服务可访问不代表模型可用。保留既有服务，结束本次临时进程。

## 合成与验收

根据授权文稿、语言和音色分段，每段最多 4096 字符。用标准输入传文稿可避免正文进入命令行。
只使用已授权的音色。可选 `omnivoice`、`mlx-audio`、`sherpa-onnx`、英文 `kittentts`、
`qwen3-tts`、`qwen3-tts-base` 或 `voxcpm2`。按[模型与音色预检](references/runtime.md)核对实际配置。
用 `--instruct` 传风格要求。需确认音色时给 synthesize 或 batch 加 `--strict-voice`，清单无法核实时停止。
小雅仅用于非商用测试。商用先查权重和音色许可。
在工作目录选择与已装模型对应的命令。

```bash
python3 <skill-root>/scripts/voice.py synthesize --model sherpa-onnx --language zh --text "中文配音测试。" --output zh.wav
python3 <skill-root>/scripts/voice.py synthesize --model omnivoice --language zh --output narration.wav < narration.txt
python3 <skill-root>/scripts/voice.py synthesize --model kittentts --language en --text "Local voice test." --output test.wav
```

仅使用本地 VoiceStudio。默认 OmniVoice 权重也限非商用，详见固定源码中的
`backend/config/model_licenses.json`。核对所选模型、音色和素材的授权。失败时不切换后端。
`synthesize --speed` 默认 1，允许 0.25 至 4 的有限数，调速后重新测时。

## 逐句配音与转写

输入和输出路径以同一个授权工作目录为准，拒绝越界、符号链接及覆盖。三个 JSON 合同均为
`schema_version: 1`，字段见 `scripts/schemas/` 下的 jobs、takes 和 transcript schema。

```bash
python3 <skill-root>/scripts/voice.py batch jobs.json takes
python3 <skill-root>/scripts/voice.py transcribe original.wav --engine mlx-whisper --language zh --output transcript.json
```

视频配音先用 `wuyong-vedio` 的 `validate` 生成 `jobs.json`，保持文件和语句顺序不变。
`batch` 按顺序合成 WAV，在新目录生成 `takes.json`，交给视频技能的 `plan`。
每条记录的 `sample_count / rate` 是实际秒数。已有片的 `window_us` 以微秒计，含起点、不含终点。
超窗保留完整 WAV 并标记 `needs_rewrite`。先精简文稿，必要时小幅调速，再生成任务并使用新目录重试。
拟音与旁白分轨，按[交接说明](references/runtime.md)将动作声交给 wuyong-vedio。
中途失败查看 `partial_receipt.json`，不能把残缺批次交给视频技能。

需要旁白词时码时，运行 `python3 <skill-root>/scripts/voice.py align-takes takes/takes.json aligned --engine mlx-whisper`。
仅在 `word_timed_count` 大于零时给 plan 传 `--narration-words aligned/words.json`。缺词的句子使用句级字幕。
原声证据另用 transcribe。使用 `doctor` 中 `active_local_asr` 显示的真实本地引擎，
拒绝远程引擎和 `whisper-1` 等别名。按秒读取 `segments` 和 `words`，缺失词时码时不插值。
转写需要额外的本地识别权重。遇到 HTTP 409 检查权重，403 核对许可与访问权限，
400 核对引擎和参数。保留阻断回执，禁止自动代签许可或改用云服务。

最低离线检查为 `python3 -B <skill-root>/scripts/selftest.py`。实际交付须核对时长、采样率、
SHA-256 和结果路径，抽听发音、断句及末句完整性。未试听时把听感标为 `unverified`，
仅完成部分语句时报告 `partial`。
