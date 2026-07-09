# Understand-Anything Adoption Notes

## 采用

- graph-first understanding
- source / page / schema 分层
- deterministic manifest
- implicit relationship proposal
- graph validation
- domain graph
- guided tour
- explorer as projection

## 不采用

- 不安装插件
- 不复制源码
- 不复制 dashboard
- 不复制 prompt
- 不复制 plugin metadata
- 不创建其私有目录作为主格式
- 不引入 auto-update hook
- 不引入外部运行依赖

## 本地落地

本 skill 以目标知识库自己的配置和文件格式为准。`.understand-anything/` 不作为主格式；如需兼容导出，只能输出 adapter / export proposal。
