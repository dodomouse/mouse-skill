# Verification routing

只在高风险 review、验证生成新 Diff、非标准 oracle 或用户要求独立 reviewer 时加载。字段级合同由 `../internal-modules/wuyong-verification-gate/` 维护。

- 验证产生合法 snapshot、codegen、lock、formatter 或 golden 变化时，重新分类 Diff 并重跑受影响检查。
- 高风险 review 在宿主可用时使用 fixed real diff 的 fresh reviewer；宿主不可用时采用 self-review、targeted tests 与 residual-risk 说明。
- 只有用户明确要求独立 reviewer 时，缺少它才是硬阻断。
- 不因 Diff hash 更新或缺少 opaque Host object 否决由真实命令、oracle 和 Scope audit 支持的 PASS。
