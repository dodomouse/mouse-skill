# Root Migration Proposal

## Root

CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT

## Current State

记录 exists、empty、README.md、AGENTS.md、registry/、project_slug、task_id、run_id、layout_status。

## Existing Governance

README:
AGENTS:

如果存在 README.md 或 AGENTS.md，必须先遵守已有规范。

## Gap Against Wuyong Layout

说明与 CONTEXT_ROOT / ARTIFACT_ROOT / KNOWLEDGE_ROOT 默认 root layout 的差异。

## Proposed Non-Destructive Changes

只允许新增索引、模板、manifest 或 proposal。默认生成 migration proposal，不搬迁历史内容，不删除文件。

## Files To Add

## Files To Modify

## Files Not To Touch

## Requires User Confirmation

必须用中文编号选项确认后才能执行迁移改造或初始化。

## Rollback / Safety Notes

记录如何撤销新增文件，以及如何继续遵守已有规范。
