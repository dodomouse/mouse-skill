# Skill Maintenance

内部、按需、只读的 Skill/Module 维护能力。

- 外置版本关系实现：`scripts/check_versions.py`
- Registry 与 capability 一致性：使用仓库根级 canonical validator/generator
- 不包含安装器、公开 facade、自动升级或通用“如何审计”提示词
- 普通 Direct Execution 不加载
