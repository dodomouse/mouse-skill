# 一句话生成动画与配音视频（Autopilot）

`V` 为 `media.py` 绝对路径。当用户用一句话（或附带产品/文档 URL）要求生成带动画和配音的视频时，宿主模型担任**导演 + 事实核查 + 分镜设计**，将需求编译为一份 `autopilot.json`，再由 `autopilot` 一条命令完成：**事实表核查 → 词典发音替换 → 本地 VoiceStudio 自动启停合成（`--auto-serve`） → 实测时长反推精确帧数 → 无头 Chrome 逐帧渲染程序化动画 → 采样级音效混音与字幕烧录 → 响度与拼图质检**。

```bash
python3 "$V" autopilot autopilot.json out_dir --base-assets base_assets.json
# 单镜修改增量复用（未变更口播与画布镜头自动跳过 TTS 与无头 Chrome）：
python3 "$V" autopilot autopilot_v2.json out_v2 --base-assets base_assets.json --reuse-from out_dir
# 零 TTS / 零浏览器秒级改字幕或切双语/单语与视觉预设（音频包比特级复制）：
python3 "$V" reburn-captions out_dir/stages/delivery out_reburn --captions patch.json --lang both --caption-preset tech_cyan
# 导出离线零外部依赖分镜工作台 storyboard.html + 8 维外部补镜提示单 prompts.json：
python3 "$V" workbench autopilot.json out_workbench --base-assets base_assets.json
```

制作产品或科普片时，按[分镜与复核](direction.md)填写场景级 direction，再用 workbench 对照重点镜头、主体特征和复听词。

## 1. 事实与三轨文本规范

- **禁止虚构参数**：带外部 URL 或技术指标的宣传/讲解片，先只读核实原文并在顶层 `facts[]` 记录 `{claim, source_url, quote}`；未经原文核实的指标严禁写入画面或口播。官网/品牌图片须在 `base_assets.json` 登记实际 SHA-256 并注明授权状态。
- **三轨文本分离 + `lexicon` 发音词典**：
  - `scene.text`：口播底稿，经顶层 `lexicon` 按最长键优先确定性替换后送 TTS（离线中文 `mlx-audio` / Kokoro 会按拼音切分拉丁字母，英文缩写宜映射为纯中文拟音字如 `{"CRY5620": "西阿歪五六二零", "IP67": "艾批六七", "PTP": "批替批"}`）；
  - `scene.caption_text`（可选）：烧录与导出 SRT 的干净字幕，支持 `\n` 上下双行中英双语（结合 `caption_preset: "clean_sans" | "cinema" | "warm_gold" | "tech_cyan"`）；
  - `scene.visual.*`：Canvas 画面上的精确工业排版数字与短标签（支持 `16:9` 横版与 `9:16` 竖版原生重排）；或设 `{"kind": "external_clip", "asset_id": "...", "clip_in_us": 0}` 混排经核验的实拍/外部视频片段（自动静音导入，避免自带乱配乐）。
- **三轨混音与转场**：顶层可选 `bgm`（引用已授权本地音频 `asset_id` 或显式非旋律环境铺底 `"preset": "ambient_pad"`，自动头尾淡入淡出并在人声窗口按 `duck_db` 平滑压低）、`transition: {"kind": "soft_dip", "frames": 6}` 镜内柔和黑场过渡，以及 `cover: {"scene_id": "...", "at": 0.7}` 定格封面抽帧。每次成片默认同时保留无字幕纯净母带 `film_clean.mp4` 与带字幕成片 `film.mp4`。

## 2. 八类确定性程序化动画镜头（`visual.kind`）

全片建议 5–8 个镜头交替编排节奏（避免连续同类图表）：

1. `product_showcase`：引用 `base_assets` 中的真实产品图（`image_asset_id`），支持悬浮/推近/高光扫过（`motion`）、声波或 FFT 频谱背景环（`backdrop_ring`）、非透明底自动玻璃托盘，以及 `0..1` 归一化锚点折线引线 `callouts: [{x, y, label, value, side}]`。
2. `acoustic_spec`：1–4 组大字缓动滚动数字计数器（`specs`）+ 底部固定种子声波演化为 1/3 倍频程 FFT 频谱柱。
3. `kinetic_hero`：开场/收尾徽章、大标题错峰弹入与几何光环。
4. `flow_diagram`：2–5 个节点与连线脉冲粒子流动（适合架构、同步拓扑与数据流）。
5. `concept_cards`：2–4 张毛玻璃卡片错峰入场与顺次聚光扫掠（适合模块化对比与卖点矩阵）。
6. `code_terminal`：暗色终端逐字打字机命令与输出渐显。
7. `metric_chart`：横向/纵向动态增长指标条。
8. `timeline_steps`：延伸进度主轴与依次点亮的里程碑节点。

## 3. 视觉自检与 V1 → V2 迭代

`autopilot` 在 `<out_dir>/autopilot_receipt.json` 返回 `video`、`loudnorm_video`（设置 `loudnorm_lufs: -16.0` 时）、`contact_sheet`、`verification` 及 `overflow_warnings`（Canvas `measureText` 溢出告警）。宿主必须查看 `contact_sheet.jpg` 与首尾抽帧：若发现引线偏移、字卡拥挤或断句不佳，调整 `autopilot.json` 对应场景参数在新目录输出下一版（如 `V1.mp4` → `V2.mp4`），最多自动返工 2 轮。

## 4. 纯编码 Agent 路线的客观边界

本管线擅长**参数与文字零变形、真机图 2.5D 动效 + 频谱/HUD 引线、架构拓扑与采样级声画卡点**；但无法仅凭 2D 图凭空生成任意角度写实 3D 旋转（需品牌方提供受权 `.glb` 走 `render-3d` Blender 管线）或真人外场实拍镜头（需实拍素材或专用视频生成模型提供环境空镜）。交付时须如实说明已核实项与 `unverified` 范围。
