## 工程制作与剪辑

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
先核对音频时长。--audio 替换原声，旁白长于工程时停止。要压低并保留原声时使用上面的 video_first 流程。

```bash
python3 "$V" render film output.mp4
python3 "$V" render film narrated.mp4 --audio narration.wav
```

检查解码结果、分辨率、时长及所需音轨，再抽看首中尾、字幕和转场，核听声画同步。
交付可编辑工程和成片路径。任何引擎失败都应说明原因和未验证项。
## 从多镜头时间轴创建工程

运行 plan 后，在同一工作区中选择一种引擎。优先用 HyperFrames。

```bash
python3 "$V" init hyperframes film --timeline timeline.json
python3 "$V" init remotion react-film --timeline timeline.json
```

只接收 audio_first。初始化时复核全部输入，复制所需画面、混好的旁白（含 `sfx[]` 混音轨）和时间轴快照；分镜或时间轴可选指定 `motion_preset`（`editorial_clean`、`product_launch`、`explainer_geometric`、`kinetic_type`）切换确定性缓动、错峰编排与字卡进度条风格。
HyperFrames 将镜头和还原原稿标点的词/句时码写入 index.html。Remotion 从 timeline.json 和 files.json 读取镜头和素材映射。
两者均支持推近、实拍裁切、分屏、数据卡和动态字幕。没有可信词时码时按句显示。
修改分镜后重建时间轴和新工程。按上面的 render 命令输出（含 `timeline.json` 的工程在省略 `--audio` 时会自动封装并校验内置 `media/speech.wav` 音轨及逐句活跃能量，拒绝静音成片）。
