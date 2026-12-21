---
name: wuyong-vedio
description: 用 HyperFrames 或 Remotion 制作、剪辑和渲染视频，用 GPT-code-video-skills 分析视频内容、架构、分镜、节奏和提示词。单独配音用 wuyong-voice。
---

# 视频制作与拆解

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

Codex 和 Gemini 使用同一入口 `scripts/media.py`，沿用当前 `task-wizard+route_modifier=video` 范围。
以下用 V 表示本技能的脚本绝对路径，工作目录为用户项目。先运行 `python3 "$V" doctor`。
外部目录 M 默认为 `~/.local/share/mouse-skill/media`，可用 MOUSE_MEDIA_HOME 指定。
未安装时按授权从 mouse-skill 根运行 `python3 external-projects/media.py setup --only video`。
只执行可信项目，素材和项目留在本地，联网素材、云端渲染及收费服务需符合用户授权。

## 理解已有影片

只请求分析时不渲染。对用户提供的本地视频执行以下命令，使用新的输出目录。

```bash
python3 "$V" analyze source.mp4 breakdown
```

此命令调用 GPT-code-video-skills 的 reverse_video_probe.py。先看 storyboard.jpg，再根据
structure.json 和 shots_manifest.json 检查 shots/ 下的镜头三联帧。Codex 用 view_image，
Gemini 用 read_file 或宿主看图能力。快切、字幕变化、静态长镜头要补看原片相应时间段。
核听原声或读取有时间戳的转写，静音区间无法说明台词。缺少音频或视觉证据时标明未核实部分。

完成内容和架构分析时，在 VIDEO.md 中补全有证据的观察，去掉已完成项的占位说明。
按时间码说明主题与受众、开场如何提出问题、各段如何推进和收束、镜头与音画对应关系。
技术讲解片另列画面中可见的系统组件、数据流、依赖和边界。区分画面事实、讲述者观点和推断，
不要仅凭镜头猜测真实实现。保留关键帧路径。只有检查过实际内容后才报告语义分析完成。
按需读取 M 下 GPT-code-video-skills/references/ 中的 11（拆解流程）、12（视听分类）、
13（提示词与 VIDEO.md）手册。用户要求反推时，说明推测的构图、运动、时长和转场，避免声称获得原始提示词。

## 制作与剪辑

按指定引擎执行。网页动效、讲解和剪辑优先 HyperFrames。复杂数据、React 组件和逐帧计算优先 Remotion，
使用前核对项目适用的 Remotion 授权。以下两种初始化任选其一，目录必须是新目录。

```bash
python3 "$V" init hyperframes film
python3 "$V" init remotion film
```

- HyperFrames 项目编辑 index.html，使用本地 GSAP、有限时长和可定位的暂停时间轴。
  按需参考 M 下 hyperframes/skills/hyperframes/SKILL.md，剪辑时显式设定素材入点和持续时间。
- Remotion 项目编辑 index.jsx，保留 Film 合成或用 --composition 指定，按帧推导状态。
  按需查阅 M 下 remotion/packages/skills/skills/remotion-markup/SKILL.md。node_modules
  链接指向共享依赖，不在该目录运行 npm install，交付源码时跳过链接。

用实际文稿与素材替换示例，按旁白和字幕时码对齐镜头。配音交给同级 wuyong-voice，
先核对音频时长。已有音轨需混音时在项目中完成，--audio 会替换原声并截到视频时长。

```bash
python3 "$V" render film output.mp4
python3 "$V" render film narrated.mp4 --audio narration.wav
```

检查解码结果、分辨率、时长及所需音轨，再抽看首中尾、字幕和转场，核听声画同步。
交付可编辑工程和成片路径。任何引擎失败都应说明原因和未验证项。
