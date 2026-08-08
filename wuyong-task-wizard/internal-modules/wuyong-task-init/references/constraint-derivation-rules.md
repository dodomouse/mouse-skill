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
project_policy_is_advisory_for_future_tasks: true
current_task_authorizes_necessary_repository_local_changes: true
maps_do_not_override_no_touch_or_readonly: true
```

项目画像、地图、知识与静态扫描可以为最终 `change_scope_map` 提供因果证据，但不能把无关修改
包装成必要支持，也不能覆盖 `no_touch`、readonly/freeze 或仓库边界。package/schema/protocol/CI/
migration 等 material change 只增加相关验证，不触发 scope expansion 用户确认；真正执行生产
migration 仍由 Policy 的生产边界处理。
