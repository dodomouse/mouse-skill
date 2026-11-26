---
name: wuyong-image
description: 通过真实图像后端生成或编辑栅格图片，校验本地输入、产图文件、尺寸和透明度；代码原生矢量图及严谨工程图除外。
---

# Wuyong Image

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

直接调用归一化为 `task-wizard+route_modifier=image`，沿用当前 Wizard 的 Scope、Policy 和
Verification Gate；不创建第二次 Session 或额外确认。

照片、插画、游戏素材、封面、透明抠图及现有栅格图片改动触发。SVG 图标系统或代码原生素材优先编辑
原格式；严谨流程图、架构图和状态图交给 Diagram Designer。明确不画图时不调用后端。

## 真实生成与编辑

优先使用当前宿主原生图像后端（无需 API key）：Codex 调用 `image_gen__imagegen` 并用 `view_image` 核看；Gemini / Antigravity 调用 `image-generator` 子代理并用 `read_file` 核看；Claude Opus（Claude Code）用 `Read` 核看并调用宿主已挂载图像 MCP（`mcp-imagegen`）或经用户明确授权的标准 API。先校验请求：

```bash
python3 <skill-root>/scripts/image_runtime.py prepare --workspace <workspace> --operation generate --prompt "..." --output output/mouse.png
python3 <skill-root>/scripts/image_runtime.py prepare --workspace <workspace> --operation edit --prompt "..." --reference output/mouse.png --output output/mouse-edited.png
```

`prepare` 返回 `status: prepared`、`host_backends` 与 `tool_arguments`（默认 `tool` 为 `image_gen__imagegen`，兼容 `--tool image-generator|mcp-imagegen`），**尚未生成图片**。Agent 须真实调用宿主工具；缺失或失败返回 `unavailable` 并说明原因，禁止交付 `prompt_only`、假图、SVG 替身或伪造 URL。代码提供 `execute_host(request, callable)` 桥，CLI 不伪装调用会话工具。

编辑前先用宿主看图工具（`view_image` / `read_file` / `Read`）查看每张参考图，再按 `referenced_image_paths` 调用后端；保留要求不变的主体、文字、构图与透明度，不覆盖原图，新生成不传 reference。`--transparent` 要求真实透明像素；`--size` 为构图提示；精确尺寸用 `--exact-size WIDTHxHEIGHT` 校验，不符须报告，禁止静默缩放。

宿主工具产出图片文件后，统一以 `host-imagegen` 接收校验：

```bash
python3 <skill-root>/scripts/image_runtime.py receive --request request.json --source-file <actual-backend-output.png> --backend host-imagegen
```

`request.json` 为 `prepare` 输出的原始 JSON。`receive` 核对请求摘要、引用新鲜度、图像格式、解码像素、尺寸和透明度，排他写入 workspace 新文件并输出 SHA-256 receipt。产物校验不认证调用身份；须同时具备真实宿主调用记录与看图工具（`view_image` / `read_file` / `Read`）视觉核验，不能仅凭 PNG 头或 mock 宣称通过。

## 输入、权限和失败边界

单次最多 5 张工作区内本地参考图，每张最多 20 MiB；提示词最多 16 KiB。拒绝链接、目录、异常图像、
超大像素和工作区外目标；输出已存在时停止，使用新文件名。输入、提示词和图片仅限本次任务授权材料，
不得把凭据写进请求或 receipt。不读取用户认证文件，不安装后端，不启动常驻服务。

可选标准 Image API 入口见 `references/api-backend.md`，**仅当用户明确选择 API/模型/网络费用路径时**
使用；本次 Host 失败不构成切换许可。API key 从当前进程环境读取，不进入 argv、请求文件或日志。
本地无凭据或依赖时说明不可用；不得伪造生成成功。

## 交付与核验

交付实际图片路径、请求摘要、产物 receipt、后端类型及视觉核对结果。`prepared`、mock callback、
版本检查和文件校验均不能单独证明真实生成。格式/尺寸/透明度失败时不得报告完成，最终状态由
Verification Gate 决定；未运行的 API 或平台路径标记 `unverified`。

最低回归：`python3 <skill-root>/scripts/selftest.py`。
源身份、许可证和采用边界按需读 `references/upstream.md`，普通作图不全读维护材料。
条件材料按 [Context Pointer](../registry/context-pointers.json) 的 `load_when` 选择；
标准 API 仅在有对应可信授权时加载 [API 后端](references/api-backend.md)。
