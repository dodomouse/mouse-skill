---
name: wuyong-voice
description: 使用本机 VoiceStudio 将文字合成为配音、旁白或语音文件，按需配合视频制作。仅写台词、分析录音、选型或开发接口时不触发。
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

检查固定源码、隔离运行环境和本地 HTTP 服务。服务未启动时，先确认已有 VoiceStudio 桌面版是否运行。
需要从源码启动时，使用 mouse-skill 安装的外部仓库 `$MOUSE_MEDIA_HOME/VoiceStudio`。
源码尚未就绪时，在 mouse-skill 仓库目录执行 `python3 external-projects/media.py setup --only voice`。
默认根目录为 `~/.local/share/mouse-skill/media`。仅在安装依赖已获授权且缺少运行环境时执行
`setup`，它使用 uv 和上游锁文件安装。首次使用模型可能另需下载权重，核对模型许可、网络授权及磁盘空间。
不要将台词、凭据或声音样本上传给外部服务。

```bash
python3 <skill-root>/scripts/voice.py setup
python3 <skill-root>/scripts/voice.py serve
```

首次下载已授权的 Hugging Face 权重时，使用 `serve --allow-downloads`。默认以 Hugging Face 离线模式启动。
`serve` 占用前台，仅监听回环地址。另开进程执行 `doctor` 等待服务就绪。
按需用 `--port` 指定相同端口，默认 3900。任务结束后停止本次启动的临时服务，保留原有服务。
服务就绪只说明 API 可访问，模型可用性以实际合成为准。

## 合成与验收

根据授权文稿、语言和音色分段，每段最多 4096 字符。用标准输入传文稿可避免正文进入命令行。
只使用已授权的音色。引擎可选 `omnivoice`、`mlx-audio`、`sherpa-onnx` 或仅支持英语的 `kittentts`。
中文非商用测试可用 [Sherpa-ONNX 小雅](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-zh_CN-xiao_ya-medium-int8.tar.bz2)。
其 MODEL_CARD 标注训练数据集限非商用。商用须另选许可合适的模型。
英文 [KittenTTS Mini 0.8](https://huggingface.co/KittenML/kitten-tts-mini-0.8) 约 82 MB，
中文小雅压缩包约 14 MB。缓存根目录为 `$MOUSE_MEDIA_HOME/voice-data/models/`，分别存放在
`models--KittenML--kitten-tts-mini-0.8` 和 `vits-piper-zh_CN-xiao_ya-medium-int8`。
用 `doctor` 检查 `kitten_cache` 和 `xiao_ya_cache`。只有缺失且已获下载授权时，才按需选择下面一条命令
（需要 curl 及 Python 3.11.4+）。下载后自动核对 SHA-256，已有同名目录时停止，保留原文件。

```bash
python3 <skill-root>/scripts/voice.py install-model kittentts
python3 <skill-root>/scripts/voice.py install-model xiao-ya-noncommercial
```

英文模型由服务自动查找。中文小雅仅用于非商用任务，每次启动 `serve` 前在同一终端设置模型目录。

```bash
export OMNIVOICE_SHERPA_MODEL="${MOUSE_MEDIA_HOME:-$HOME/.local/share/mouse-skill/media}/voice-data/models/vits-piper-zh_CN-xiao_ya-medium-int8"
```

在工作目录选择与已装模型对应的命令。

```bash
python3 <skill-root>/scripts/voice.py synthesize --model sherpa-onnx --language zh --text "中文配音测试。" --output zh.wav
python3 <skill-root>/scripts/voice.py synthesize --model omnivoice --language zh --output narration.wav < narration.txt
python3 <skill-root>/scripts/voice.py synthesize --model kittentts --language en --text "Local voice test." --output test.wav
```

用户允许使用系统语音时，macOS 可显式选择 `--backend say --voice Tingting`。使用 `--backend say` 时不能传 `--language` 或 `--model`，语言由系统音色决定。若用户指定
VoiceStudio，失败时保留原始失败状态，禁止静默切换后端。输出为工作目录内的新 WAV 文件。
核对回执中的实际后端、时长、采样率与 SHA-256，抽听发音和断句。未试听时把听感标为
`unverified`，失败时说明阻塞点，分段未全部完成时报告 `partial`。视频配音将实际音频路径和时长交给
`wuyong-vedio`，按声音长度对齐画面与字幕。
