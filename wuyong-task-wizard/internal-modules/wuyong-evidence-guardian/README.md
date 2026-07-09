# wuyong-evidence-guardian

## 定位

规划、收集、索引和校验证据，维护 evidence manifest，并执行 `ARTIFACT_ROOT` / `CONTEXT_ROOT` 分流。

## 适用场景

- 需要把 raw evidence 与 Markdown context 分离。
- 需要把 terminal / worker / test 大输出压缩成 Markdown 摘要，同时保留 raw artifact。
- 需要记录 pass / partial / blocked / unverified。
- 需要把 artifact 路径、hash、命令和结论写成 evidence manifest。
- 需要检查压缩摘要是否足以支撑结论，尤其是 high / critical 内容是否有原文链接。

## 不适用场景

- 保存 secret、token、cookie、账号密码或私钥。
- 把截图、trace、JSON、录屏或二进制材料写进 Markdown-only context。
- 在没有证据时宣称 pass。

## 输入

- 显式 `ARTIFACT_ROOT`、`CONTEXT_ROOT` 和 Markdown context 边界。
- 验证命令、raw evidence 路径和结论。
- 数据分类和脱敏要求。

## 输出

- evidence manifest。
- artifact links。
- compressed observation Markdown 和 raw artifact link。
- 缺失证据、未验证项和下一步最小动作。
- Evidence Compression Gate，阻止 summary-only 高风险结论、缺失原文链接和 forbidden compression violation。

## 与其他 wuyong skill 的关系

- 支撑 `wuyong-task-playdown` 的 ARTIFACT_ROOT 分流。
- 为 `wuyong-knowledge-router` 提供可审计证据。
- 为 observational context compression 提供 raw evidence 不丢失的 manifest 边界。
- 可接收 `wuyong-testcase-normalizer` 的测试证据。

## 安装

```bash
bash wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/scripts/install.sh
```

PowerShell:

```powershell
.\wuyong-evidence-guardian\scripts\install.ps1
```

## 自检

```bash
bash wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/scripts/self-test.sh
python3 scripts/run_evidence_compression_gate_selftest.py
```

## 轻量工具

```bash
python3 wuyong-task-wizard/internal-modules/wuyong-evidence-guardian/scripts/evidence_compression_gate.py --claims-file claims.json --format markdown
```
