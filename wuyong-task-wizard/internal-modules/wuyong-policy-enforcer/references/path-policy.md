# Path Policy

## Path Boundary 与任务范围

```text
Path Allowed 不等于 Task In Scope。
```

Path Boundary 只回答是否越出 workspace root 或命中明确 `no_touch`；它不做逐文件写前审批。
`allowed_paths` 只作为兼容性的 initial hint，不是 ACL。Scope Lock 在最终真实 Git 或 filesystem diff 上判断
`requested_change|required_support|test_or_verification_support|generated_or_tool_output|unrelated_change`。

工作区边界路径使用 canonical workspace root；`no_touch` 递归覆盖全部子路径。完成用户目标所需的
支持文件、测试和生成产物可直接修改；不存在逐文件审批或扩围授权 API。

普通 workspace-local 路径不因缺少 allowed-path list 而阻断。工作区外目标未由用户指定、明确
`no_touch`、readonly/freeze 或敏感 secret path 仍阻断。

禁止越权写 no-touch paths；禁止 raw evidence 进入 Markdown context。
