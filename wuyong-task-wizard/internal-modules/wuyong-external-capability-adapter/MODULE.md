---
name: wuyong-external-capability-adapter
description: 在 Wuyong Policy、Path、Test Oracle、Evidence 与 Verification envelope 内解析 Superpowers 方法提供者，生成可审计 MethodInvocation，并在宿主不可调用或身份不兼容时无损回退。
---

# wuyong-external-capability-adapter

本 module 是 provider-neutral 的方法选择桥，不是第二个公开入口，也不复制第三方方法正文。

## 职责

1. 消费 bootstrap provider observation，并通过 `wuyong-task-wizard/scripts/provider_trust.py` 重新校验 canonical receipt、固定安装位置和 live method hashes；调用方自报状态不构成信任根。
2. 另行校验当前宿主 skill catalog 的精确可调用性；磁盘内容验证只证明 provider provenance，不能单独证明宿主已加载该 skill。
3. 把任务 phase 映射到精确 `superpowers:*` skill。
4. 生成符合 `wuyong-task-wizard/schemas/wuyong-method-invocation.schema.json` 的 `MethodInvocation`，记录 canonical observation、receipt 与 install kind 绑定。
5. 默认使用 `external_primary`；缺失、不兼容、live observation 无法复验或当前宿主 catalog 不可调用时使用 Wuyong legacy fallback。
6. 强制保留 Policy Decision、Path Boundary、Test Oracle、Runtime Observation、Artifact、Verification 与 Publish Package Gate。

## 禁止

- 不自行安装、升级或执行第三方 provider。
- 不把文件存在写成 `invocation_status=used`。
- 不扩大读写、网络、凭据、Git、commit、push 或 publish 权限。
- 不让 provider 或 fallback 声明最终完成。
- fallback 切换不得让 provider 和 fallback 各执行一次有副作用动作。

## 验证

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-external-capability-adapter/scripts/self-test.py
```
