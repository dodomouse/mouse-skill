# Verification Gaps

```json
[
  {
    "claim_ids": [
      "C-CODEXMGR-DEFINITION"
    ],
    "current_evidence": "candidate evidence is insufficient for canonical admission",
    "gap_id": "G-CODEXMGR-RUNTIME",
    "gap_type": "runtime",
    "priority": "P2",
    "reason": "本次只读取了项目规范和静态结构，没有启动本地管理服务。",
    "related_claim_ids": [
      "CLM-ebf0ae34e52e6f69"
    ],
    "related_source_ids": [
      "SRC-CODEXMGR"
    ],
    "required_evidence": "CodexMgr selftest、后端接口测试和前端构建结果",
    "review_status": "review_required",
    "risk_if_unverified": "本地界面和接口可能与文档描述不一致。",
    "source_ids": [
      "SRC-CODEXMGR"
    ],
    "status": "open",
    "suggested_validation": "运行 codexmgr selftest、后端测试和前端 build。",
    "title": "CodexMgr 本地运行行为未在本次分析中启动验证"
  },
  {
    "claim_ids": [
      "C-DIRECT-DEFINITION",
      "C-MANAGED-DEFINITION",
      "C-SCOPE-DEFINITION",
      "C-VERIFICATION-DEFINITION"
    ],
    "current_evidence": "candidate evidence is insufficient for canonical admission",
    "gap_id": "G-RUNTIME-PATHS",
    "gap_type": "runtime",
    "priority": "P1",
    "reason": "项目规范定义了 Direct Execution 与 Managed Workflow，但本次分析未执行所有平台和恢复场景。",
    "related_claim_ids": [
      "CLM-caa3f35de264c642",
      "CLM-da81ddeb6d35da7f",
      "CLM-dd6f58d135532859",
      "CLM-e96bcec928d5c11b"
    ],
    "related_source_ids": [
      "SRC-AGENTS",
      "SRC-SCOPE",
      "SRC-VERIFICATION",
      "SRC-WIZARD",
      "SRC-WORKFLOW"
    ],
    "required_evidence": "跨平台完整测试、恢复测试和真实范围审计结果",
    "review_status": "review_required",
    "risk_if_unverified": "规范与实际运行行为可能发生漂移。",
    "source_ids": [
      "SRC-AGENTS",
      "SRC-WIZARD",
      "SRC-WORKFLOW",
      "SRC-SCOPE",
      "SRC-VERIFICATION"
    ],
    "status": "open",
    "suggested_validation": "运行 Windows 完整检查，并在 Linux 和 macOS 持续集成中复核平台专项路径。",
    "title": "核心任务路径需要持续运行验证"
  }
]
```
