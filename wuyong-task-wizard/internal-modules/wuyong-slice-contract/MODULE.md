---
name: wuyong-slice-contract
description: 当内部任务需要把用户请求压缩成一个可验收的小任务切片，并用 allowed/no-touch、change budget、verification 和 stop_when 控制执行边界时使用。
---

# wuyong-slice-contract

`wuyong-slice-contract` 是 Wuyong Skill Cluster 的完整内部切片协议，保留给 Managed Workflow、large-playdown、takeover 和 `execution.runtime`。普通任务不加载本 Module；普通 Direct Execution 使用 Wizard 内存中的轻量 Scope Lock。

## 优先入口

- 模板：`templates/slice-contract-template.md`
- 复杂度预算：`references/complexity-budget.md`
- 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

## 核心约束

- 每个 slice 只能有一个 `primary_goal`。
- 每个 slice 只能有一个 `primary_output`。
- 每个 slice 必须声明 `business_value` 和从入口到集成或验证闭环的 `vertical_path`。
- 每个 slice 必须声明 `demo_or_verify` 和对端到端集成收口负责的 `integration_owner`。
- 每个 slice 必须声明 `dependency_status: ready | blocked`；`blocked` 时必须列出 `blocked_by`，且不得进入执行或推进到下一 slice。
- 没有 `allowed_files` / `allowed_reads` 时，只能继续澄清或只读计划；不得执行写操作。
- 写 slice 必须有 `allowed_writes`、`allowed_files`、`no_touch`、`max_change_budget` 和 `verification_command` 或等价验收标准。
- 没有 `verification_command` 且没有等价 `done_when` 验收标准时，最终状态最多只能是 `unverified`。
- 超出 `max_change_budget` 时必须停止，状态写 `out_of_scope`，并建议拆新 slice。
- 需要产品、业务、权限或取舍判断时必须停止，状态写 `blocked`，并问用户。
- 只有 `status=done` 可以进入下一个 slice；只有 done 可以进入下一个 slice；`partial`、`blocked`、`unverified`、`out_of_scope` 都会停止 pipeline。
- 默认不允许改依赖、数据库、全局配置、锁文件、发布配置或跨多个业务模块，除非用户明确授权。
- optional reviewer / verifier agents 只能作为审查加速，不能作为完成证据。

## Slice Contract 字段

必填字段：

- `slice_id`
- `slice_type`
- `primary_goal`
- `primary_output`
- `business_value`
- `vertical_path`
- `demo_or_verify`
- `integration_owner`
- `dependency_status`
- `blocked_by`
- `allowed_reads`
- `allowed_writes`
- `allowed_files`
- `no_touch`
- `max_change_budget`
- `verification_command`
- `done_when`
- `stop_when`
- `evidence_required`
- `continuation_policy`
- `status`

允许状态：

- `pending`
- `running`
- `done`
- `partial`
- `blocked`
- `unverified`
- `out_of_scope`

## 标准流程

1. 提取用户目标，只保留一个可验收 `primary_goal`。
2. 如果发现多个目标，拆成多个 slice；当前 slice 只处理第一个可验收目标。
3. 定义唯一 `primary_output`、`business_value` 和端到端 `vertical_path`，避免只交付不能独立产生价值的横向层。
4. 定义 `demo_or_verify`、`integration_owner`、`dependency_status` 和 `blocked_by`；只有 `dependency_status=ready` 才能进入执行。
5. 明确 `allowed_reads`、`allowed_writes`、`allowed_files` 和 `no_touch`。
6. 套用两层变更预算：记录 `expected_files`、`expected_module_count` 和 `material_expansion_signals`。文件数量只作为风险信号，不单独决定越界。
7. 确认 `verification_command` 或可审查的 `done_when`。
8. 执行前检查 `stop_when`：跨新业务模块、新公共合同/依赖、Schema/Migration、构建/CI/发布配置、无法映射 Acceptance 的大量文件、缺验收、业务判断和敏感路径都必须停。
9. 执行后按证据设置状态；只有验证通过且满足 `done_when` 才能写 `done`。

## 按需读取

- `references/complexity-budget.md`：需要判断任务是否过大、是否必须拆 slice 时读取。
- `templates/slice-contract-template.md`：需要生成标准切片契约时读取。

## 交付与验证

交付必须包含：

- 完整 Slice Contract。
- `business_value`、`vertical_path`、`demo_or_verify` 和 `integration_owner`。
- `dependency_status` 和未就绪时的 `blocked_by`。
- 当前状态和状态理由。
- 是否允许进入下一 slice。
- 验收命令或等价验收标准。
- 超出范围时的新 slice 建议。

最低验证：

```bash
bash wuyong-task-wizard/internal-modules/wuyong-slice-contract/scripts/self-test.sh
```
