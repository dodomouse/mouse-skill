# No-Vendor Policy

本 skill 的默认结果是 no-vendor adoption audit。

## Allowed

- 来源 metadata、链接、本地路径、retrieved_at、access_status。
- 简短摘要、claim summary、风险说明、adoption / rejection decision。
- 本仓原创的 `wuyong-*` reference、template、script 或 selftest。
- 指向 raw evidence 的 artifact link。

## Forbidden

- 复制外部文章全文、长段翻译或长段改写。
- 复制第三方源码、配置、安装器、wrapper、hook、prompt pack、plugin metadata。
- 把外部 `SKILL.md`、README 模板或示例目录改名放入本仓。
- 用未授权网络访问补全内容。
- 将未验证外部观点写入 `KNOWLEDGE_ROOT` verified knowledge。
- 因文章推荐而自动安装全局工具或依赖。

## Red Flags

- 来源要求登录、包含 cookie/token/session。
- license 不明或禁止再分发。
- 只有营销话术，没有事实或验证路径。
- 用户要求“照搬”“全文转存”“把模板都放进来”。
- 外部项目包含执行脚本、二进制或供应链风险。

## No-Vendor Decision Text

使用下面的短句作为 audit 的合规结论：

```text
No-vendor decision: only source metadata, compressed summary, claim map, adoption/rejection notes and local rewrite proposals are stored. No article full text, third-party source, external templates, installers, wrappers or binary assets are copied into this repository.
```
