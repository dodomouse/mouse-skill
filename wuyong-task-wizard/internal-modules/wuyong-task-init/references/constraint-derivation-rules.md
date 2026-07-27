# Constraint Derivation Rules

项目约束是未来 Scope Lock 的建议输入，不是授权。

- `protected_paths`：用户 no-touch、凭据路径和 Git metadata；
- `high_risk_paths`：真实存在的 CI、migration、schema、infra、security 配置候选；
- `generated_paths`：真实存在或配置明确声明的生成目录；
- `excluded_paths`：依赖、缓存、构建输出和用户显式排除；
- `default_no_touch`：高置信保护建议，不扩大 allowed paths。

固定 authority：

```yaml
current_user_task_overrides_project_suggestion: true
project_policy_does_not_grant_write_access: true
code_map_does_not_grant_write_access: true
business_map_does_not_grant_write_access: true
```

项目画像、地图、知识与静态扫描都不能把路径加入当前任务的 `change_scope_map`。Material
Expansion 仍必须由当前用户请求和当前 Scope Session 授权。
