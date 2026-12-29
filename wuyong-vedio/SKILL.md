---
name: wuyong-vedio
description: 一句话生视频、检索公开素材、混剪、配音、加字幕或拆解影片。支持 FFmpeg、HyperFrames 和 Remotion。单独合成旁白用 wuyong-voice。
---

# 视频制作与拆解

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

Codex 和 Gemini 使用同一入口 `scripts/media.py`，沿用当前 `task-wizard+route_modifier=video` 范围。
V、A 分别指 media.py 与同级 wuyong-voice/scripts/voice.py 的绝对路径。
在用户授权的项目根目录执行，数据路径相对该目录，禁止符号链接和上级目录。每次选择新的输出文件和目录。
M 默认指 `~/.local/share/mouse-skill/media`，可用 MOUSE_MEDIA_HOME 指定。
双时间轴需要 Python 3.11+、jsonschema 4 和 FFmpeg/ffprobe，可直接使用 PATH 中的程序。
先运行 `python3 "$V" doctor` 分层探活（Web 工程加 `--require-web`）。
未装 Web 引擎时按授权从 mouse-skill 根运行 `python3 external-projects/media.py setup --only video`。
只执行可信项目，素材和项目留在本地，联网素材、云端渲染及收费服务需符合用户授权。

## 理解已有影片

仅分析不渲染。对本地原片执行

```bash
python3 "$V" analyze source.mp4 breakdown
```

此命令调用 GPT-code-video-skills 的 reverse_video_probe.py。先看 storyboard.jpg，再根据
structure.json 和 shots_manifest.json 检查 shots/ 下的镜头三联帧。Codex 用 view_image，
Gemini 用 read_file 或宿主看图能力。快切、字幕变化、静态长镜头要补看原片相应时间段。
核听原声或读取有时间戳的转写，静音区间无法说明台词。缺少音频或视觉证据时标明未核实部分。

在 VIDEO.md 用有证据的观察替换占位说明。
按时间码说明主题与受众、开场如何提出问题、各段如何推进和收束、镜头与音画对应关系。
技术片另列可见组件、数据流、依赖和边界。区分画面事实、讲述者观点和推断，
不要仅凭镜头猜测真实实现。保留关键帧路径。只有检查过实际内容后才报告语义分析完成。
按需读取 M 下 GPT-code-video-skills/references/ 中的 11（拆解流程）、12（视听分类）、
13（提示词与 VIDEO.md）手册。用户要求反推时，说明推测的构图、运动、时长和转场，避免声称获得原始提示词。

## 本地素材成片与原片配音

改编、试拍、广告、科普或粗剪先读[分镜与复核](references/direction.md)。
需要公开素材或宿主生图时，先按[素材检索与署名](references/assets.md)核实来源和授权，保留台账。
一句话或按网页生成动画配音片，读[一键生片](references/autopilot.md)运行 `autopilot`。
需要三维镜头、手持轨迹或 Poly Haven 素材时，按[外置 Blender](references/blender.md)探测、渲染并验帧。
终端/数学/特效镜头或粗剪按[外置插件](references/plugins.md)执行。
按 `registry/context-pointers.json` 的 `load_when` 读取[分镜和时间轴示例](references/timeline.md)（含拟音导入 `import-foley`、词时码与响度质检）。
宿主核实内容与素材授权、逐句写稿。新片 audio_first 按实测语音定画面时长。
原片 video_first 按上节核实画面后标注窗口，超窗先缩句重录，禁止截断。
用 validate 生成任务，交给 wuyong-voice batch，再 plan、compose 和 verify。
最低检查为技能目录的 `python3 -B scripts/selftest.py`。缺少烧录条件须交付 SRT 并标为 partial。

## 工程制作与剪辑

需要编辑 HTML 或 React 时按[工程命令](references/projects.md)使用 HyperFrames 或 Remotion。
核对引擎许可，只渲染可信工程。交付时核实解码、音轨和首中尾画面，未核听的音画同步标为 unverified。
