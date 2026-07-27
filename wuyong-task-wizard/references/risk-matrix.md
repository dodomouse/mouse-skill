# Risk Matrix

仅在需要展开 Wizard 的执行决策时读取本文件；普通 Direct Execution 不在启动时加载。

| 信号 | Testing | Review | Isolation |
| --- | --- | --- | --- |
| 文档、静态配置、局部低风险修改 | verify | self | current-workspace |
| 稳定 Bug、普通业务逻辑 | regression | self | current-workspace |
| 协议、算法、状态机、公共 API | tdd / contract | independent | risk-driven |
| 安全、认证、权限、迁移 | negative / rollback | independent | worktree |
| 跨模块大重构、并发、资源生命周期 | regression / integration | independent | worktree |
| UI 视觉、硬件集成 | render / E2E / HIL | risk-driven | risk-driven |

只有不同选择会改变业务结果、触及高风险授权边界或缺少必要业务规则时才询问用户。技术实现存在多个合理选择时，由模型自主选择并在结果中说明关键取舍。

```yaml
default_user_interactions: 0
max_user_interactions_per_task: 10
dominant_safe_option: auto_resolve
```

风险信号本身不自动构成问题。先查工程事实；只有证据仍不足、影响属于业务/目标/
Acceptance/范围/不可逆或外部授权、没有明显安全默认项且模型不能代替用户决定时，才由
Decision Gate 计一次交互。一次只问一个维度；相同未解决决定复用记录。第 11 次问题以
`user_interaction_limit_reached` 阻断。该计数不得读取、修改或复用 Managed Workflow
的 `max_iterations`，并且必须绑定宿主签发任务身份与仓库身份，不能由 Session ID、
目录或调用方整数重置。

Scope Lock 在所有风险等级始终生效。文件数量只作为风险信号，不单独判定越界；出现新业务模块、公共合同、依赖、Schema/Migration、构建、CI、发布配置或从局部修复转为架构改造时，属于 Material Scope Expansion，必须在写入前请求一次最小授权，并通过 `authorize-expansion` 把批准记录到既有 Scope Session 后再获得路径授权；禁止新建 Session 或预加载扩围冒充授权。代码整洁、Warning、技术债、相邻失败或最佳实践不构成授权理由，直接记录为范围外发现。
