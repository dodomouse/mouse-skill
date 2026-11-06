# Wuyong Image 运行入口

真实栅格图生成和编辑使用 Host `image_gen__imagegen`。`scripts/image_runtime.py prepare` 仅验证并
准备请求；Host 必须实际调用工具，再由 `receive` 验证和保存真实输出。缺少后端返回 `unavailable`，
不能用提示词、mock、SVG 或远端 URL 代替图片。

本地运行库使用 Python 标准库；PNG 支持带 CRC 和有界像素流验证的 8-bit 非交错图。
JPEG/WebP 的完整解码需要已有 Pillow，缺少时明确不可用，不自动安装。编辑输入不会被覆盖，
输出采用新文件名。图片头、摘要和透明像素证明文件性质，不能证明视觉质量或后端调用身份。

独立安装：`scripts/install.ps1` 或 `scripts/install.sh`，支持现有统一安装参数 `--scope`、
`--copy`、`--link`、`--dry-run`。普通生成任务不运行安装器。
平台自测入口位于 `scripts/windows/`、`scripts/linux/`、`scripts/macos/`；
最低测试为 `python3 scripts/selftest.py`，完全离线，不消耗模型额度。mock 测试不算真实产图验收。

真实能力验收应保留：一次 Host 生成、一次 Host 编辑、实际输出图片、请求和产物摘要，以及两张图的
视觉核对记录。完整调用规则见 `SKILL.md`，固定来源和许可冲突见 `upstream.lock.json`。
