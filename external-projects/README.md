# 外部项目与 Provider

`external-projects/` 保存外部项目的采用边界、固定版本、冻结依赖和兼容性信息。外部能力提供方（Provider，即由 mouse-skill 内部适配器核对并受控调用的工具）不是 Wuyong 的权威数据源，也不会成为公开 Skill。

## 统一元数据

- `provider-catalog.json`：描述 Provider 身份、能力和默认运行政策，不保存可执行的任意命令。
- `provider-lock.json`：固定发布版本、提交、归档完整性、依赖锁、构建依赖轮文件和适配器版本。
- `compatibility-matrix.json`：声明当前版本、平台、运行时、能力与 fixture 集的兼容关系。
- `locks/`：只保存从已审计发布清单生成的仓库级冻结依赖文件及其最小项目清单，不复制上游源码；上游清单与依赖锁的 Git 对象身份另行固定，便于复核生成依据。
- `providers/`：分别说明 Graphify、code-review-graph、CodeGraph、Archify 和 XERJ 的采用与回退边界。
- `fixtures/`：登记无网络确定性测试应覆盖的场景。

Graphify、code-review-graph 和 CodeGraph 默认不把源码复制进本仓库。XERJ 安装固定发布的本机二进制，保留许可证与发布说明，不编译源码。Archify 的既有固定快照在网络安装、离线缓存、兼容解析和完整回退均通过端到端验证前继续保留；新安装统一由 Provider Manager 处理。

## 运行规则

- 标准根安装先准备、核对并握手全部必需 Provider，再安装公开 Skills。
- 任一必需 Provider 失败时不得开始更新公开 Skills。
- 五个代码智能 Provider 的离线缓存必须包含对应平台的固定产物，以及各 Provider 需要的冻结运行依赖与固定构建依赖；缺少任意一项时直接失败，不回退联网。Graphify 和 code-review-graph 的 `requirements.locked.txt` 由 active lock 已绑定的 `uv.lock`、`pyproject.toml` 与固定 extras 生成，并由离线 `uv export --frozen --no-header` 漂移检查逐字核对，缓存不能用自造 requirements 缩小依赖集合。CLI-Anything 不进入该缓存：CLI-Anything 继续是必须预先安装并核对的兼容依赖。
- 普通 Wizard 任务不联网安装、检查更新或升级 Provider。
- Catalog 和 Lock 不得包含 `install_command`、`shell`、`pre_install_script`、`post_install_script` 或 `arbitrary_argv` 等任意命令字段。
- 下载、安装、身份确认和参数构造只能由仓库内受审查的 Provider-specific adapter（特定 Provider 适配器）完成。
- `cli-anything` 的 required 语义继续由现有外部能力注册表维护，不由新 Catalog 重复解释。

确定性检查：

```powershell
py -3 external-projects\validate_provider_metadata.py
py -3 external-projects\validate_provider_metadata.py --selftest
py -3 external-projects\validate_registry.py
py -3 scripts\provider_manager_selftest.py
py -3 -B scripts\provider_side_effect_probe.py selftest
py -3 scripts\provider_routing_selftest.py
py -3 wuyong-task-wizard\internal-runtime\provider-hub\selftests\test_provider_hub.py
py -3 -X utf8 -B wuyong-code-review\selftests\code_review_selftest.py
py -3 -X utf8 -B wuyong-business-map\scripts\code_business_link_admission_selftest.py
```

这些检查由正式 full 聚合统一执行；普通无网络自测不下载 Provider，也不会启动 MCP、Hook、watch 或常驻进程。

成功升级会在同一 Skill 安装根的 `.wuyong-third-party/previous-install` 中只保留上一组完整的 Provider、公开 Skills、运行清单、安装回执和身份元数据。需要恢复时必须显式指定安装根：

```powershell
py -3 scripts\provider_manager.py rollback --target-root <SkillInstallRoot>
```

回滚只接受与当前 `installation_id` 绑定的这一代快照，并复用安装锁。首次安装、快照缺失、身份不符、路径含链接对象或目标越出安装根时会直接阻断；回滚中途失败时会尽力恢复回滚前的当前组合并写入有界失败回执。

旧四项组合可正常升级为含 XERJ 的五项组合，安装失败仍自动恢复原组合。升级成功后，显式历史回滚到旧四项组合会在事务开始前返回 `unsupported_provider_set_migration`，保留当前安装和旧快照。五项组合之间的历史回滚继续使用现有流程。

真实 Provider 端到端验收（显式选择；普通自测不会运行）：

```powershell
$env:WUYONG_EXTERNAL_PROVIDER_E2E = "1"
py -3 scripts\provider_e2e.py <已完成标准安装的Skill根>
```

三平台端到端工作流还会在根安装前后运行 `provider_side_effect_probe.py`，独立比较全局包、PATH、配置、Git Hook 与 Provider 相关残留进程；比较结果与 Provider Manager 自身回执分开保存。

该命令实际执行 Graphify 代码提取及固定本地 Markdown/PDF 提取器，核对中文、章节或页码定位和候选边界；同时执行 code-review-graph 建图与差异影响、CodeGraph 索引与符号查询，以及 Archify 的 Typed IR（带类型的图形中间表示）校验与交付。离线路径不请求模型后端，模型辅助语义增强另行授权。

## 音视频外部仓库

这些项目为可选依赖。Codex 和 Gemini 共用两个技能以及同一个本地运行目录。需要 Git、
Python 3.11+、Node.js 22.19+、npm、Chrome 和 uv。只安装视频或语音源码时给 setup 加
`--only video` 或 `--only voice`。在 mouse-skill 根执行以下命令。

```bash
python3 external-projects/media.py setup
python3 external-projects/media.py verify
python3 wuyong-vedio/scripts/media.py doctor
python3 wuyong-voice/scripts/voice.py setup
python3 wuyong-voice/scripts/voice.py doctor
```

默认目录为 `~/.local/share/mouse-skill/media`。如设置 MOUSE_MEDIA_HOME，应给两端传入相同绝对路径。
setup 按 [media.lock.json](media.lock.json) 检出分离的 HEAD，视频命令使用
[锁定的 npm 包](locks/media/package-lock.json) 和独立的 FFmpeg。verify 离线核对来源、提交、
已跟踪文件、npm 清单和直接依赖。遇到版本不符或本地改动就停止，升级时在新目录验证后再切换。

| 外部项目 | 用途和授权 |
|---|---|
| [HyperFrames](https://github.com/heygen-com/hyperframes) | HTML + GSAP、时间轴和导出，Apache-2.0 |
| [Remotion](https://github.com/remotion-dev/remotion) | React 逐帧渲染，使用前检查[授权资格](https://www.remotion.dev/pricing) |
| [GPT-code-video-skills](https://github.com/zhenbai123/GPT-code-video-skills) | 切镜、抽帧、视听分类与拆解手册，MIT，另见上游 NOTICE |
| [VoiceStudio](https://github.com/debpalash/VoiceStudio) | 本地合成服务，AGPL-3.0-only，模型有独立使用条件 |

视频示例见 [wuyong-vedio](../wuyong-vedio/SKILL.md)。分析命令提取证据，主题、叙事和架构由宿主查阅关键帧并结合音轨核实。
语音的 setup 只安装运行依赖，模型按需另取。启动服务、选模型和验证音频见 [wuyong-voice](../wuyong-voice/SKILL.md)。

### 可选视频工具

[原帖](https://x.com/nuannuan_share/status/2137364463527563705)列出 12 个项目。[作者补充](https://x.com/nuannuan_share/status/2137364465897353346)建议先用约 30 秒的小样检查选镜、连续性、节奏和切点。可以先用现有 HyperFrames 和本地旁白试剪，按具体镜头需求再选工具。下表链接指向固定提交，名称可直接传给 `--repo`。

| 源码仓库 | 接入方式 | 用途与限制 |
|---|---|---|
| [`hyperframes`](https://github.com/heygen-com/hyperframes/tree/1d6a8392ec771cc74550b8f9c9b1359dc66b277e) | 已有渲染引擎 | 用 HTML 时间轴做动效和字幕。沿用 0.10.58 及配套 npm 锁。 |
| [`camera_shakify`](https://github.com/EatTheFuture/camera_shakify/tree/a59d9f91dd899dd5e8539dec1e7d5d2c69516920) | 已接入三维模板 | 采样 9 组 CC0 手持轨迹。仅解析固定数据，不加载插件。 |
| [`MMAudio`](https://github.com/hkchengrex/MMAudio/tree/974010a026c731054592d8f777218bd9d85a6c24) | 已接入产物导入 | 按画面生成拟音，不能合成旁白。权重为 CC BY-NC 4.0，仅考虑非商业用途。单独推理并核听后导入 WAV 或 FLAC。 |
| [`mcp-for-blender`](https://github.com/ahujasid/mcp-for-blender/tree/b4b723bbe1f26c3c24ac14802c31eabddc50b0d9) | 外部搭景 | 用自然语言控制 Blender。能执行代码，只在受信环境手动使用，技能不连接常驻服务。 |
| [`OpenUSD`](https://github.com/PixarAnimationStudios/OpenUSD/tree/c90657089762f2031ee24a0f253b545c18c53840) | 外部场景交换 | 用于跨工具组织场景、材质和动画。当前模板不直接读取 USD，先在外部渲染。 |
| [`infinigen`](https://github.com/princeton-vl/infinigen/tree/3a33ea7191a9cece395eb572ee6136643b3c2a80) | 外部造景 | 程序化生成场景，可制作环境空镜。按渲染预算先做低分辨率测试。 |
| [`BlenderGIS`](https://github.com/domlysz/BlenderGIS/tree/2add45ffec547f419cc77563a7fe976fd6c8f0c4) | 外部地理场景 | 导入地形与地图。另查底图和高程数据的使用范围及署名要求。 |
| [`MoGe`](https://github.com/microsoft/MoGe/tree/7ff472ddecc2f05fa2efc5396337b3e0de5f7247) | 外部几何估计 | 从单图估计深度和几何，适合试验视差。权重为 CC BY-NC-SA 4.0，固定版 v3 不支持 macOS。 |
| [`Gaffer`](https://github.com/gregzaal/Gaffer/tree/f6633b80e9263607c358a11ae0531c02cc073c6f) | 外部布光 | 在 Blender 中管理灯光和 HDRI，适合手动对照产品光照。另核 HDRI 授权。 |
| [`sam-3d-objects`](https://github.com/facebookresearch/sam-3d-objects/tree/f91db411c50efee93d8db7aeb323885650f6f722) | 外部物体重建 | 从图像生成物体模型。先核对 SAM 许可和权重访问条件，遮挡面需实物参考核对。 |
| [`mpfb2`](https://github.com/makehumancommunity/mpfb2/tree/30c159e4632ce72a6c0c6ec9650987cf432608cc) | 外部角色制作 | 在 Blender 创建人物。另核角色、服饰和第三方素材授权。 |
| [`freemocap`](https://github.com/freemocap/freemocap/tree/18901a2f4a1007aee25184de8ba37e7c535356b3) | 外部动作采集 | 从拍摄素材提取动作，先确认出镜者授权，重定向到角色骨架后复核运动。 |

在仓库根按需检出。只做手持镜头时，省去下面的 `--repo MMAudio`。已有拟音可直接导入，无需检出 MMAudio。

```bash
python3 external-projects/media.py setup --repo camera_shakify --repo MMAudio
python3 external-projects/media.py verify --repo camera_shakify --repo MMAudio
python3 external-projects/media.py status --only optional
python3 wuyong-vedio/scripts/media.py blender-doctor
```

- 默认 `setup` 和 `verify` 仍处理原有四个仓库及视频 Node 依赖。`status` 默认列出全部仓库。未选择安装的工具显示 `missing_or_modified` 不影响默认校验。
- `--only video` 包含原视频工具与 Node 依赖，`--only voice` 仅处理 VoiceStudio 源码，`--only optional` 处理全部 11 个可选源码仓库。大多数项目无需一起下载。
- `--repo` 区分大小写，可重复，不能和 `--only` 混用。仅处理指定源码，即使选择 hyperframes 也不会准备 Node 环境。源码检出不安装 Blender、插件、模型权重或各项目依赖。运行时保持同一 `MOUSE_MEDIA_HOME`。
- 参见[手持镜头](../wuyong-vedio/references/blender.md)、[拟音授权、独立推理与导入](../wuyong-vedio/references/timeline.md)和[分镜拟音定位](../wuyong-vedio/references/autopilot.md)。其余九项按各自上游说明在外部制作。可将已渲染并核验授权的短片登记到[素材清单](../wuyong-vedio/references/timeline.md)，按 `external_clip` 静音混剪。技能不执行这些项目的脚本。
