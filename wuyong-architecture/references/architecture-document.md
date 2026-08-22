# Architecture Document

## 目标、输入与输出

输入已接受的 Map 数据、ADR、证据、评审与迁移摘要；输出符合模板的 `architecture-map.md`，后续可从同一 JSON 数据生成离线 HTML，而不是维护第二份事实正文。

## 工作流

1. 校验 schema version、稳定 ID、枚举、source revision 和引用闭包。
2. 明确 current/target/transitional 与 verified/candidate/unverified/stale 两个维度。
3. 生成人类摘要，但结构化 JSON 块保持唯一机器事实投影。
4. 用 `architecture_map.py validate` 验证；大日志和 secret 不进入 Map。

## 与现有能力的关系

HTML/Markdown 只是可重建投影；Business Map、Code Map、ADR 和源码继续拥有各自事实。明确要求图形时再由 Wizard 调用 Diagram Designer。
