---
name: wuyong-artifact-provenance
description: Managed Workflow 的确定性 artifact、trace、claim-evidence、完整性、脱敏与稳定纠错提案能力；Direct Execution 不加载。
---

# wuyong-artifact-provenance

本模块只在 Managed Workflow 需要持久化 evidence，或用户明确要求记录稳定纠错提案时加载。
它不是总结器、知识路由器或普通任务 closeout 流程。

## 合同

- `repository_root`、`CONTEXT_ROOT=<repository_root>/codex_context` 与
  `ARTIFACT_ROOT=<repository_root>/codex_artifact` 必须是 canonical absolute roots。Trace 内文件名使用
  repository-relative POSIX path；拒绝绝对路径、`.`、`..`、反斜线、越界与 symlink/reparse ancestor。
- `ARTIFACT_ROOT` 保存 raw logs、trace、截图、录屏、JSON dump 和二进制；`CONTEXT_ROOT` 只保存摘要、
  manifest、handoff 与 links。Raw link 必须引用 manifest 中相同 `artifact_id` 和路径；Context item
  必须使用 bounded content type，并只引用 manifest 中存在的 artifact。
- claim 使用 `evidence_refs[{artifact_id,sha256}]` 或 digest-bound
  `source_links[{uri,sha256}]`；`verified` claim 不得只依赖摘要或无法复算的字符串链接。
- manifest、trace、claim、knowledge proposal 与 Context 摘要不得包含 secret 或 raw payload。文本
  artifact 从实际读取 bytes 做确定性 secret scan；自报 `redacted` 不能替代扫描。
- artifact manifest 通过安全相对路径、size 和 SHA-256 绑定真实文件，并校验 claim/trace 引用闭包。
  `restricted` 只有在存在可验证平台 capability 时才可支持；当前没有该 adapter，因此 fail closed。
- 长期知识只生成 `verified|assumption|not_knowledge` 分类的 material proposal。每项 statement 必须
  绑定 digest source 或 manifest ref 并记录 residual risk；未经请求的 proposal 不自动写入知识库。
- correction 只接受显式用户纠错、重复错误、稳定项目 gotcha 或用户明确沉淀请求；禁止自动反思和普通命令失败自动记录。
- correction CLI 只生成脱敏的 `proposal_only` JSON payload，永不接受 `proposal_root`、`allowed_roots`、`no_touch` 或 caller 自报的 allow receipt，也不写文件。用户明确要求知识/correction 写入时，当前任务本身就是授权来源；宿主在同一动作中执行 canonical Policy Enforcer 与 Scope Session 后直接通过受控写路径完成，不产生第二次询问。未经请求时仍只保留 proposal。
- manifest 与所有输入 metadata 通过 Task Context 的 anchored descriptor 安全读取，读取前后校验
  size、对象和祖先 identity；artifact SHA-256 与 secret scan 只使用本次 descriptor 读取到的 bytes，
  避免 check-then-read。
- Direct Execution 的 Managed `runtime_artifact` 仍为 `none`，不加载本模块。通用 Wizard Session
  Store 只维护最近三组 bounded summary、基础 artifact manifest 与 secret scan；它不生成本模块的
  provenance/claim/knowledge 权限，也不能把 session manifest 冒充完成证据。

## 确定性入口

```bash
python3 scripts/evidence_compression_gate.py --claims-file <claims.json> --manifest <manifest.json> --artifact-root <ARTIFACT_ROOT> --format json
python3 scripts/tool.py validate-claim-evidence --claims <claims.json> --manifest <manifest.json> --artifact-root <ARTIFACT_ROOT>
python3 scripts/tool.py validate-trace --trace <trace.json> --manifest <manifest.json> --artifact-root <ARTIFACT_ROOT>
python3 scripts/tool.py verify-manifest --manifest <manifest.json> --artifact-root <ARTIFACT_ROOT>
python3 scripts/tool.py validate-knowledge-proposal --proposal <proposal.json> --manifest <manifest.json> --artifact-root <ARTIFACT_ROOT>
python3 scripts/tool.py propose-correction --trigger user_explicit_correction --project-scope <project> --statement <rule> --source-reference <evidence>
```

Verification Gate 仍是唯一完成权威；本模块只验证 provenance，不把 worker 结果、摘要或 proposal 当作完成证据。
