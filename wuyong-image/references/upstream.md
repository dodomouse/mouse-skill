# 来源与实现边界

本技能的 Python 运行时和测试为仓内原创实现，真实产图由 Host `image_gen__imagegen` 或用户明确
选择的标准 Image API 完成。不复制未经许可核验的外部脚本，不把提示词准备当作生成实现。

历史图像来源 `barbaraledbettergq/blog-image-claw-skill` 已固定观察为 2.0.1，发布文件摘要见
`../upstream.lock.json`。其 ClawHub 版本声明 MIT-0，`package.json` 声明 MIT，六文件发布包没有
LICENSE 原文，因此状态为 `license_conflict`，未 vendor 或执行其代码。其 Node 脚本调用 Neta 服务，
需要在命令行传 token；本地不采用这一凭据路径，不默认启用 Neta、账户或费用。

本地只采用尺寸/风格选择、真实图片输出和参考图编辑这些能力目标，并用独立 Host 执行桥、边界校验、
图片解码与产物 receipt 实现。原服务的 UUID 引用与 Host 本地参考图是不同合同，不宣称服务兼容。

当前 Host 自带 imagegen 使用说明作为运行环境事实，未复制其 Skill、脚本或安装器。工具输出可能
保存在 Host 的 generated_images；用户工程素材必须复制到授权工作区，保留后端原输出。
实际工具调用与产物记录才证明本次能力可用；工具名出现在列表里不等于已产图。

升级检查由仓库统一外部能力目录负责：先核对固定版本、文件摘要、许可证与可执行路径差异，再决定
是否需要重新整合和回归，不在日常生成时追随 latest。此页面和本地 lock 不证明远端新鲜度。
