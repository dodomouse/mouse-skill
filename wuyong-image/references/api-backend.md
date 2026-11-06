# 显式标准 Image API 后端

默认 Host 工具不需要凭据。只有用户明确选择 API、模型、端点及其费用路径时，Agent 才可调用
宿主 Python API `execute_api(request, model=..., base_url="https://api.openai.com/v1", authorization_context=...)`。
宿主通过 `get_policy_engine()` 取得同一 canonical Policy 类型；`AuthorizationContext` 必须绑定真实当前用户
指令和动作，在同一进程得到 `allow` 后才读取凭据并发出请求。普通 CLI 或 JSON 不能创建这个授权。
环境变量 `OPENAI_API_KEY` 提供临时 API key；不接收命令行 key，不读取认证缓存，不写入 receipt。

实现使用标准库 HTTPS，生成调用 `/images/generations` 的 JSON，编辑调用 `/images/edits` 的 multipart；
只接受返回的 `b64_json` 实际图片，不盲目下载服务返回的任意 URL。每次只有一张输出，无自动重试；
超时后的服务结果未知时先核对服务状态，不能直接重新提交。拒绝重定向，避免凭据转发。

此路径需有当前任务 Policy 授权；布尔值、字典和 CLI 开关均不授予网络或费用权限。
错误信息不回显服务响应正文或 token。当前端点严格限定 `https://api.openai.com/v1`，拒绝任意主机、
额外端口、用户名、密码、查询串和片段，防止把环境中的 key 发往不相关服务。
不同模型的尺寸与透明参数支持不一，应核对选定服务合同；本地不自动换模型或增加费用。

本次已实测 Host 生成与编辑；API 路径仅用隔离 mock transport 验证请求和错误边界，真实 API 运行
状态为 `unverified`。普通自测不会访问网络或使用真实凭据。

接口合同核对来源：[官方生成接口](https://developers.openai.com/api/reference/resources/images/methods/generate)、
[官方编辑接口](https://developers.openai.com/api/reference/resources/images/methods/edit)。此实现未复制 SDK 或
第三方 Skill；调用参数按明确选择的服务和模型校验，不默认选择付费模型。
