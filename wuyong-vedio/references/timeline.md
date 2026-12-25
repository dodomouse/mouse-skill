## 本地素材成片与原片配音

宿主按主题核实内容、准备有使用权的本地素材、写逐句分镜。只用本地 VoiceStudio 配音。
缺素材或缺引擎时说明缺口，不把工程或提示词当成成片。所有 JSON 采用 UTF-8 和 `schema_version: 1`。
字段与限制见 `scripts/schemas/`。每片最多 100 句、600 秒。

新片采用 `audio_first`。例如，先把以下内容保存为 storyboard.json。音色须已安装并符合用途。

```json
{
  "schema_version": 1, "mode": "audio_first",
  "canvas": {"width": 1280, "height": 720}, "fps": {"num": 30, "den": 1},
  "tts": {"model": "mlx-audio", "voice": "zf_xiaobei", "language": "zh", "speed": 1.0},
  "scenes": [{"id": "opening", "text": "从这里开始。", "asset_ids": ["cover"], "pause_ms": 200}]
}
```

默认每句引用一张 PNG、JPEG 或 WebP。自备素材核实授权后填写 assets.json，替换实际 SHA-256。
自备素材的 `verified` 由调用者声明。公开素材和宿主图片改用[登记命令](assets.md)生成台账。

```json
{"schema_version":1,"items":[{"id":"cover","kind":"image","path":"cover.png","sha256":"替换为文件的64位小写十六进制摘要","rights_status":"verified"}]}
```

已有视频采用 `video_first`。先按 SKILL.md 的影片分析步骤看片核听，保留关键帧和原声证据。在 assets.json 登记
`kind: video` 的原片。把分镜的 mode 改为 video_first，添加指向原片的 source_id，省略 canvas、fps。
每句改用 `{"id":"opening","text":"从这里开始。","window_us":[300000,2300000],"evidence":["shot_001"]}`。
窗口从首个视频显示帧计时，单位为微秒，含起点、不含终点，按时间排列且不得重叠。给重要原声留空。

```bash
python3 "$V" validate storyboard.json assets.json jobs.json
python3 "$A" batch jobs.json speech
# 可选：一键生成保留原稿标点的逐词时码清单 words/words.json
python3 "$A" align-takes speech/takes.json words --engine mlx-whisper --language zh
python3 "$V" plan storyboard.json assets.json speech/takes.json timeline.json --narration-words words/words.json
python3 "$V" compose timeline.json delivery --caption-style srt --caption-preset clean_sans
python3 "$V" verify timeline.json delivery/film.mp4 review
# 基于 delivery/film_clean.mp4 零重混音（-c:a copy）重烧单语/双语字幕或切换预设：
python3 "$V" reburn-captions delivery delivery_warm --lang both --caption-preset warm_gold
# 可选：按平台响度标准（如 -16 LUFS）导出两遍 loudnorm 标准化派生成片
python3 "$V" loudnorm delivery/film.mp4 delivery/film-16lufs.mp4 --target-i -16.0
```

可给 plan 追加 `--transcript transcript.json`，引用 voice.py transcribe 生成的原声转写。
句级字幕按实测旁白时长生成。新片累计实际采样时长，末帧向上取整。原片保留相对显示时间戳和时长，
有原声时在旁白前后渐降、恢复。遇到 `needs_rewrite` 先缩句或适度调速，重新生成并复测，禁止截掉句尾。
修改源文件后重新执行校验和计划，不能直接改时间轴。缺字幕滤镜或中文字体时保留 captions.srt 并报 partial。
核对 delivery/receipt.json 和 review/verification.json，抽看首中尾、字幕和转场，抽听每句结尾及原声恢复。
未听看时感知质量保留 unverified。最低验证用 `python3 -B scripts/selftest.py`（在本技能目录执行），
有探针时另跑 `python3 -B selftests/test_analysis.py`。

## 多镜头新片

每个 audio_first 场景可独立选用以下字段。视频的声音默认静音，全片配音按实测时长排列。

| shot_type | 素材和附加字段 |
| --- | --- |
| still（默认） | asset_ids 引用一张图片 |
| ken_burns | 一张图片，zoom 从 1 到 1.5，默认推近至 1.12 倍 |
| stock_video | 一个视频，clip_in_us 为非负入点微秒，默认 0。素材须覆盖镜头和停顿 |
| split_screen | 两张图片，按 asset_ids 顺序左右排列 |
| data_card | 无素材，card 为 `{"title":"里程碑","points":["完成初剪","核验字幕"]}` |

FFmpeg 数据卡需要 libass、可用中文字体和至少 0.4 的画布宽高比。全片只有数据卡时用空的 items 数组。
画面细节与文字长度应适合画幅，交付前检查字幕与卡片是否重叠。

若要在可编辑工程里逐词高亮，可逐条转写旁白 WAV，给 plan 加 `--narration-words words.json`。
清单只收录有真实转写证据的句子，摘要取对应文件的 SHA-256。

```json
{"schema_version":1,"takes_sha256":"替换为 takes.json 摘要","items":[{"id":"opening","wav_sha256":"替换为旁白 WAV 摘要","transcript":"opening.json","transcript_sha256":"替换为 opening.json 摘要"}]}
```

每条转写中的时间相对该 WAV，词时码自动映射回原稿连续字符切片以保留标点、大小写与空格；缺词或文稿无法唯一映射时安全退回句级，摘要不符或时间越界时停止。
原片转写不能替代旁白词时码。`compose` 默认输出并烧录句级 `captions.srt`；有真实词时码且本机具备 `libass` 与中文字体时，可传 `--caption-style ass_karaoke` 烧录转义安全的动态字幕。`verify` 同时输出 `contact_sheet.jpg` 镜头中点拼图及集成响度（LUFS / dBTP）、黑场与冻结帧指标。

## 轻量程序化音效与 `sfx[]` 同步点卡点轨

无需下载重型音频模型，可直接用内置确定性合成器生成 48kHz WAV 音效并登记 `assets.json`（`kind: "audio"`），也可登记经核验的本地 CC0 WAV 音效：

```bash
python3 "$V" synthesize-sfx whoosh_fast sfx_assets --id cut_sfx
```

内置预设包括 `whoosh_fast`（默认峰值同步点 `sync_offset_us: 92000`）、`whoosh_soft`、`ui_pop`、`glass_chime`、`soft_click`、`subtle_riser`。在 `storyboard.json` 顶层可选声明 `sfx` 数组（按 `start_us = 事件时刻 - sync_offset_us` 采样级提前起播，使重音精确卡在切镜点；`allow_speech_overlap: false` 时自动拦截与旁白重叠的强音效，重叠允许时按 `under_voiceover_db` 自动压低）：

```json
"sfx": [
  {"id": "cut1", "asset_id": "cut_sfx", "scene_id": "opening", "anchor": "end", "sync_offset_us": 92000, "gain_db": -6, "under_voiceover_db": -14}
]
```
