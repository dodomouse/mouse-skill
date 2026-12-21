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
