# 外置 Blender 镜头

V 为 media.py 的绝对路径。命令在项目根目录执行，输出选新目录。无需安装 Blender 即可使用其他视频命令。
只使用可信本机程序，优先 WUYONG_BLENDER_BIN 指向的可执行文件绝对路径，其次 PATH，
最后为 macOS 的 /Applications/Blender.app/Contents/MacOS/Blender。拒绝符号链接。

```bash
python3 "$V" blender-doctor
python3 "$V" blender-doctor --probe-render --engine cycles_cpu
python3 "$V" render-3d scene.json turntable --id product
```

未找到 Blender 时返回 unavailable、blender_not_found，退出码为 2。普通探测只报告引擎和设备配置。
探活另需 FFmpeg 和 ffprobe。Apple Silicon 可用 `--probe-render --engine cycles_metal` 实测一帧，
EEVEE 在缺桌面会话的环境下可能失败。探活通过仍须核对实际镜头。设置
`engine` 为 auto、eevee、cycles_metal 或 cycles_cpu。auto 在 macOS 优先 Metal，再选 CPU，
其他平台优先 EEVEE。默认不重试其他引擎。显式设置 `allow_fallback: true` 才允许失败后尝试 CPU。
核对 receipt.json 的 requested_engine、actual_engine、fallback_used、fallback_reason。
实际引擎字段记录渲染结束时 Blender 的引擎和设备配置，不测硬件利用率。

## 场景

将下例保存为 scene.json。仅用随包提供的 GPL-3.0-or-later 模板，拒绝用户脚本、.blend 工程和外部引用。
使用独立临时目录、精简环境和出厂配置，禁止自动执行。进程以当前用户身份运行，导入前仍要核实资产来源。

```json
{
  "schema_version": 1, "template": "product_turntable",
  "width": 1280, "height": 720, "fps": 24, "frames": 72,
  "engine": "auto", "allow_fallback": false, "accent": "#45E5C5"
}
```

- product_turntable 默认展示程序化音箱。可用 model 指定工作区相对路径的静态、自包含 glb 或 gltf。
  不支持远程纹理、外部缓冲、动画、骨骼和必需扩展。hdri 可引用独立 Radiance RLE .hdr。
  用到外部资产时先核实授权，再给 render-3d 附加 `--rights-confirmed`。
- architecture_nodes 保留通用字段，将 template 改为该名称，加入以下三个字段。
  分 2 至 4 层，每层最多四个节点，连线引用节点 ID。运镜可选 push_in、pull_out、orbit。

```json
{
  "nodes":[{"id":"ui","layer":0,"label":"Web"},{"id":"api","layer":1,"label":"API"}],
  "edges":[{"from":"ui","to":"api"}],
  "camera_move":"push_in"
}
```

- data_bars_3d 保留通用字段，将 template 改为该名称，加入
  `"title":"季度产量","bars":[{"label":"Q1","value":35},{"label":"Q2","value":48}]`。
  最多 8 个正值。非 ASCII 文本需要本机支持的中文字体，请抽看片中文字。
- 完整字段见 scripts/schemas/blender_scene.schema.json。宽高为 64 至 3840 的偶数，
  总像素不超过 3840×2160，每秒 1 至 60 帧，总数 1 至 600 帧。Blender 渲染预算上限为 30 分钟。

逐帧检查 frames/ 下的编号 PNG、尺寸、解码、黑帧和单色帧，核对 shot.mp4 的帧数与时间戳。
从 receipt.json 读取首中尾画面并复核内容。可用 `--base-assets images/assets.json` 合并已有素材。
在 audio_first 分镜引用 `{"id":"intro","text":"看一下结构。","shot_type":"stock_video","asset_ids":["product"]}`，
使用 turntable/assets.json 继续[双时间轴流程](timeline.md)。镜头应覆盖旁白和停顿。

## 可选的手持镜头

在 mouse-skill 仓库根目录按需取得 [Camera Shakify](https://github.com/EatTheFuture/camera_shakify) 的固定源码，仍需单独安装 Blender。设置了 MOUSE_MEDIA_HOME 时，安装和渲染使用同一绝对路径。

```bash
python3 external-projects/media.py setup --repo camera_shakify
python3 external-projects/media.py verify --repo camera_shakify
```

在任一模板的 scene.json 顶层加入 `"camera_shake": {"preset":"WALK_TO_THE_STORE","strength":0.1}`。省略此字段沿用原机位，无需外部数据。产品近景可从 THE_CLOSEUP 试起，走动跟拍可选 WALK_TO_THE_STORE，跑动可选 HANDYCAM_RUN。全部预设见场景 schema。强度默认 0.1，须大于零且不超过 0.25。先看短样，核对主体边界和文字稳定性。精密测量或数据演示建议保持稳定机位。

只读取 SHA-256 匹配的 `camera_shakify/shake_data.py` 中的 [CC0 轨迹](https://github.com/EatTheFuture/camera_shakify/blob/a59d9f91dd899dd5e8539dec1e7d5d2c69516920/LICENSE_DATA.md)，不导入或执行插件。按原始 24 fps 与输出帧率线性插值，长镜头循环使用。逐帧在原机位局部坐标叠加位移和转角，不改变片长。回执的 `camera_shake` 记录来源、提交、预设、强度和原帧率，`input_sha256` 登记数据摘要。指定效果后若数据缺失或不符会停止，请核对独立检出目录。

## Powered by Poly Haven

仅在已授权联网时使用。通过[公开 API](https://polyhaven.com/our-api)检索，遵守
[服务条款](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md)。检索和下载保留项目标识，
交付时一并提供下载目录中的 assets.json 和 credits.md，标明 Poly Haven 和
[CC0-1.0](https://polyhaven.com/license)。这是三维原始资产清单，视频时间轴使用渲染目录的清单。

```bash
python3 "$V" polyhaven-search model table
python3 "$V" polyhaven-fetch model wooden_table_02 models --resolution 1k
python3 "$V" polyhaven-fetch hdri brown_photostudio_02 lighting --resolution 1k
```

按返回的 path 填入场景。支持 1k 和 2k，单组总下载上限 128 MiB。模型贴图和几何会打包到同一 glTF。
遇到可信 TUN 代理环境时，按[显式网络选项](assets.md#显式选项)操作。
