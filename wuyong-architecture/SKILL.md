---
name: wuyong-architecture
description: 当用户需要领域建模、限界上下文、模块边界、依赖治理、架构评审、ADR 或渐进式重构方案时使用。
---

# Wuyong Architecture

在唯一 `$wuyong-task-wizard` 生命周期内提供 Software Architecture Intelligence。公开调用归一化为 `task-wizard+route_modifier=architecture`；本 Skill 不创建第二套任务、审批、持久化或完成状态。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

## 责任边界

- Business Map 拥有业务事实；Code Map 拥有当前实现与依赖证据。
- Architecture 拥有目标边界、允许依赖、current/target/delta、长期 ADR 与迁移意图。
- Workflow Runtime 只在 Wizard 准入后持久执行；Verification Gate 才能判定任务完成。
- `architecture-map.md` 是带 revision 与 evidence status 的快照，不替代源码、Business Map、Code Map 或 ADR。

## 操作选择

根据用户意图只加载所需 operation reference。条件指针以 `registry/context-pointers.json` 为准；`load_when` 命中时完整读取对应 `references/<operation>.md`，不要向用户展示内部菜单。

| Operation reference | 触发边界 |
| --- | --- |
| `domain-analysis` | 业务能力、子域、术语和不变量 |
| `bounded-context-design` | 语义边界、数据所有权和上下文协作 |
| `module-design` | 模块职责、公开契约、公共模块判断 |
| `dependency-analysis` | current/target 依赖、循环、越界和例外 |
| `architecture-review` | 固定 revision/diff 的架构合规评审 |
| `architecture-document` | Architecture Map 的校验与文档投影 |
| `adr-management` | 长期架构决定及 supersedes 链 |
| `refactoring-planning` | current → target 的可验证迁移切片 |

多个操作有真实依赖时按 `domain → context → module → dependency → review/document/ADR/refactoring` 组合；缺失证据必须保留为 candidate、unverified 或 gap，不得补写为事实。

## Architecture Map

仓库模板为 `codex_context/templates/architecture-map.md`，独立安装副本为 `templates/architecture-map.md`。先复制模板到目标项目，再填写唯一的 `ARCHITECTURE_MAP_DATA` JSON 块：

```bash
python3 <skill-root>/scripts/architecture_map.py validate ./architecture-map.md --format text
```

所有实体使用稳定 ID；引用必须闭合。`lifecycle_state` 与 `evidence_status` 是独立轴，静态结构证据不得冒充运行验证。示例只读投影位于 `examples/mouse-finance/` 和 `examples/mouse-terminal/`。

## 不可弱化规则

1. 不把 controller/service/repository 等技术分层当成普遍业务边界。
2. 公共模块只有在语义一致、契约稳定、owner 明确、生命周期解耦且依赖更清楚时才提取。
3. Code Map stale 或 runtime 未验证时，相关结论不得标记为 verified runtime。
4. Operation reference 不是 Skill、公开入口或内部 Module，不拥有 `VERSION`、capability、Registry entry 或独立 Wizard 生命周期。
5. 分析、文档或评审不能自动启动 Managed Workflow，也不能取得 Verification PASS 权限。
