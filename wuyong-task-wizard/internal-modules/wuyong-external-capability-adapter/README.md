# wuyong-external-capability-adapter

这是 `wuyong-task-wizard` 的内部方法提供者适配层。公开任务仍从 `$wuyong-task-wizard` 进入。

普通任务默认由 native Codex 执行，不加载本目录、不探测 Superpowers。只有用户显式选择外部 provider 时才读取 trust anchors 并生成 provider-neutral `MethodInvocation` v2；旧 v1 artifact 仅用于兼容读取。provider 不可用时默认 native fallback，且 provider 永远不拥有 Verification Gate 或发布权限。

- 执行合同：`MODULE.md`
- 方法和 fallback 映射：`references/method-provider-contract.md`
- 确定性实现：`scripts/adapter.py`
- 共享 provider 信任根：`../../scripts/provider_trust.py`
- 第三方审计清单：仓库根 `external-projects/wuyong-external-capabilities.json`；源码仓库运行时会交叉校验，安装态不依赖这个 repo-only 路径，实际信任根是随 skill 安装的 `provider_trust.py` 固定锚点与 live rehash。

本目录不包含 Superpowers 或其他第三方源码。

CLI-Anything 目标程序不因存在可执行文件或声明 `readonly` 就获得自主权限。`scripts/cli_provider_adapter.py` 要求宿主先提供真实内核沙箱 backend 与固定 verifier trust anchor；verifier 必须读取受控 observation 内容并机械验证。随后 Policy 才可精确授权 capability receipt SHA256。当前没有生产 backend，默认保持 `host_capability_required` / quarantined；单测注入 runner 不代表生产权限。
