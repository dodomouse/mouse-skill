# References

本目录放 `wuyong-skill-auditor` 的按需审计参考。

- 本地集群审计优先使用仓库根 `scripts/audit_skill_cluster.py`。
- 版本一致性审计使用 `scripts/wuyong_skill_versions.py verify`。
- 外部 skill 审计只记录来源链接、观察、风险和采用建议，不 vendor 源码。
- `trigger-eval.md`: skill description、公开入口、routing matrix、prompt pack 和 selftest 的 trigger / non-trigger 覆盖审计。
