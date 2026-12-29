# VoiceStudio 环境与模型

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

`doctor` 的 `zh_frontend` 显示隔离环境中可发现的中文依赖，`null` 表示未核实。
`cached_models` 与 `asr_weight_candidates` 仅列出隔离缓存中发现的候选权重，
桌面版或自定义目录可能另有权重。`profile_count` 只统计已保存的音色档案，不含内置音色。

## 按需启动本地服务

`synthesize`、`batch` 和 `align-takes` 可选用 `--auto-serve`。省略该选项时，须有已就绪的 VoiceStudio 服务。
命令优先复用指定回环端口上的兼容服务，结束时保留它。若端口被其他服务占用或服务身份不符，
命令会停止，不会接管端口。只有连接被拒绝时才启动临时 VoiceStudio，最多等待 60 秒就绪。
临时服务以 Hugging Face 离线模式运行，需提前备好依赖和权重。无论命令成功、失败还是等待超时，
都只回收本次启动的临时服务。回执的 `auto_served` 表示本次是否启动了临时服务。

临时服务保留显式模型配置。未设置 `OMNIVOICE_MLX_AUDIO_MODEL` 时，若请求 `mlx-audio`
或本地已有 Kokoro 缓存，临时服务默认选用 `kokoro`。此设置不影响已运行的服务或后续终端会话。

在已备好 Kokoro 权重、中文前端和授权音色的 Apple Silicon 电脑上，可在工作目录试读一句普通话。
下例使用默认用户安装路径。若安装在其他目录，请替换脚本路径。确认 `intro.wav` 尚不存在。

```bash
python3 "$HOME/.agents/skills/wuyong-voice/scripts/voice.py" synthesize --auto-serve \
  --model mlx-audio --language zh --voice zf_xiaobei \
  --text "今天，我们一起看看月亮是怎样升起的。" --output intro.wav
```

## 中文前端与模型配置

若缺少 `pypinyin` 或 `cn2an`，仅在已获安装授权且完成 `setup` 后运行
`python3 <skill-root>/scripts/voice.py install-zh-frontend`。它用 uv 按固定版本和 SHA-256
安装补充依赖到独立目录，检查导入后供下一次 `serve` 使用，不改上游锁或下载模型。
启动前可设置 `OMNIVOICE_MLX_AUDIO_MODEL=kokoro`、`OMNIVOICE_ASR_BACKEND=mlx-whisper`。
`ASR_MODEL`、`ASR_MODEL_FASTER` 可指定对应模型标识或本地绝对目录。

## 模型与音色预检

`doctor` 分开报告当前活动引擎、模型、可用引擎、音色清单和缓存。清单可见不代表已加载权重。
`license_matrix` 中的 Apache-2.0 指示例权重或运行库的许可。固定版本的
`backend/config/model_licenses.json` 对多项权重仍标注 `unreviewed`。商用前逐一核实所用版本、音色和素材授权。

- `qwen3-tts` 请求独立引擎，按其环境准备 CUDA。用 MLX 版 VoiceDesign 时，在启动服务前设置
  `OMNIVOICE_MLX_AUDIO_MODEL=qwen3-tts`，合成时指定 `--model mlx-audio --instruct "平静、清晰的旁白"`。
- `qwen3-tts-base` 在固定版中是 MLX 子模型。先设置 `OMNIVOICE_MLX_AUDIO_MODEL=qwen3-tts-base`，
  确认活动引擎为 mlx-audio 且权重匹配，用 `--voice` 选择含已授权参考录音的本地档案。预检不代替授权。
- `voxcpm2` 请求独立引擎。使用 MLX 版时选择相应的 MLX 权重及 `--model mlx-audio`。

风格指令可用 `synthesize --instruct` 或 jobs 的可选 `instruct` 字段传入，限 1–512 个可打印字符，
不能全为空白。只给支持风格控制的引擎传入。批次回执保留原指令，未指定时不添加该字段。

合成前检查本机 `/engines/tts` 和 `/v1/audio/voices`。单条回执分别列出 `requested_model`、
`routed_engine`、`observed_active_engine` 和 `observed_active_model`。显式引擎可以与活动引擎不同。
若请求 OmniVoice 而服务明确路由到其他引擎，或音色不在已知清单内，停止合成。
`voice_verification: verified` 仅说明请求与预检清单相符。缺清单时标为 `unverified`，
加 `--strict-voice` 会在发送文稿前停止。核听成品后再评价声音。

## 批次中断和词时码

批次中断时，`partial_receipt.json` 记录失败条目、从 1 开始的序号和已完成 WAV 的相对路径与摘要。
保留这些文件，修正问题后换新目录重试。全部完成才发布 `takes.json`，其中任何一句超窗都要先改稿重录。

`align-takes` 使用指定的本地识别引擎逐条转写 WAV，默认 `--language zh`。输出目录须为工作区内的新相对路径。
每条转写保存在 `take-0001.transcript.json` 等文件中。`words.json` 仅引用有词时码的文件，
并绑定批次、录音和转写摘要。回执的 `fallback_sentence_ids` 列出无词时码的语句。
全无词时码时省略视频端的 `--narration-words`。视频端还会将识别文字与分镜原稿核对，异文退回句级。
不使用原片转写替代旁白时码，摘要不符、词时间重叠或越界时停止。

## 可选测试模型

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


## 同一镜头需要旁白和动作声时

先单独合成旁白。将原始 WAV 和 takes.json 一起保留，用干净人声运行 align-takes。不要把脚步声、门锁声或环境声混入识别输入，也不要把音效描述写入朗读文本。缺少 TTS 或 ASR 模型时按上面的引擎检查处理，MMAudio 不能替代两者。

把旁白批次交给 wuyong-vedio。另按镜头 ID 记录动作、相对画面首帧的偏移和拟音素材 ID，交给视频侧的 import-foley 和 autopilot 处理。换词或调速后重新测时、对齐和规划画面，再复听动作是否对准切点、辅音和句尾是否清晰。仅替换拟音时可以复用核验通过的原人声。
