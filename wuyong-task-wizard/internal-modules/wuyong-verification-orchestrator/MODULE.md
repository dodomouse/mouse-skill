---
name: wuyong-verification-orchestrator
description: 完成前验证的 Wuyong authority bridge：使用 Superpowers verification method 收集新鲜证据，并由 acceptance matrix 作唯一 completion decision。
---

# wuyong-verification-orchestrator

命令—输出—结论的通用检查方法优先委派 `superpowers:verification-before-completion`，由 `wuyong-external-capability-adapter` 解析；不可用时使用本 module 的 legacy fallback。

## Wuyong 保留职责

- Test Oracle Contract 把每项 acceptance criterion 映射到 test、lint、typecheck、build、manual、artifact 或 static review。
- Evidence Matrix 逐项记录 fresh command、exit/result、artifact、gap 和 waiver。
- `waived_by_user` 必须披露 waived scope，不能转写为 verified/pass。
- `completion_decision` 只允许 verified、partial、blocked、unverified 的受控语义；缺证据不能 pass。
- Runtime/worker/provider/loop/CLI 的结果都只是 evidence input。
- raw evidence 只写 `ARTIFACT_ROOT`；context 只写摘要、manifest 与链接。
- Verification Gate 是唯一 completion authority，之后仍需独立 Change Impact/Human Ownership/Publish gates（如适用）。

## 调用合同

1. 读取 acceptance matrix、profile、required commands 和 artifact links。
2. adapter 生成 verification MethodInvocation；Policy 未 allow 时保持 `not_started`。
3. provider 或 legacy fallback 运行新鲜验证并返回 evidence，不返回最终 Wuyong done。
4. orchestrator 对每项 claim 作 pass/gap/waiver 映射，再生成 completion decision。

## 权限边界

provider 和 legacy fallback 不得扩大命令、路径、网络、凭据、Git、commit、push 或 publish 授权；验证失败不能通过重试隐藏。

## 按需读取

- `references/verification-profiles.md`：选择验证 profile。
- `references/completion-decision-policy.md`：完成裁决。
- `templates/acceptance-matrix-template.json`：acceptance matrix。
- `templates/evidence-matrix-template.md`：claim-to-evidence 映射。

## 验证

```bash
bash wuyong-task-wizard/internal-modules/wuyong-verification-orchestrator/scripts/self-test.sh
```
