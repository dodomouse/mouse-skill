# wuyong-artifact-provenance

本模块只保留确定性 evidence gate、trace/claim validation、secret redaction、artifact integrity
和 proposal-only correction。普通 Direct Execution 不创建或加载任何 provenance artifact。

Trace 必须声明 canonical absolute `repository_root`、`context_root` 和 `artifact_root`；后两者分别
等于工程内 `codex_context` 与 `codex_artifact`。所有记录路径使用 repository-relative POSIX
syntax，并通过安全路径与 anchored descriptor 边界读取。Raw evidence 只能位于 Artifact，Context
只接受 bounded summary/manifest/handoff/link 类型。

Manifest 以 artifact id、路径、size 与 SHA-256 绑定真实 bytes。Claim 只接受
`evidence_refs[{artifact_id,sha256}]` 或 `source_links[{uri,sha256}]`，Trace、Context 与 Knowledge
引用必须闭合到同一 manifest。文本 artifact 由验证器扫描实际读取内容中的 secret；调用方自报
`redacted` 不构成证明。仓库当前没有可验证的 restricted-storage platform adapter，因此
`redaction_status=restricted` 会 fail closed。

Knowledge proposal 必须说明 `material.is_material=true` 及 rationale，并让每条 verified statement
绑定 digest source 或 manifest ref；未经请求的输出始终是 `proposal_only`，不会自动提升为项目知识。
用户明确要求写入知识或 correction 时，当前任务已经授权相应项目内受控写入，不产生第二次交互。

Correction CLI 只返回 `PROPOSAL_READY` 和脱敏的 `proposal_only` payload，`written` 永远是
`false`。它不接受 proposal root 或普通 JSON allow receipt，因而 caller 不能靠自造
`authorization_source`/`allowed_roots` 获得写能力。需要持久化时，由宿主在同一动作中重新读取
canonical Policy/Scope Session，并使用受控写 adapter；该检查消费当前任务授权，不签发第二种
capability，也不要求用户再次确认。
Manifest 与 metadata 的完整性读取使用 anchored descriptor，并在读取前后复验 size、对象与祖先
identity；hash、JSON 解析和 secret scan 使用同一次安全读取的 bytes，避免路径检查后再按名称读取。

局部验证：

```bash
python3 scripts/selftest.py
```
