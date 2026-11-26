---
name: wuyong-simplified-technical-chinese
description: 用简明技术中文撰写或改写中文技术说明、操作步骤和接口文档，并用固定上游规则与词表做只读检查。
---

# Wuyong Simplified Technical Chinese

使用固定版本的简明技术中文（STC）规范、词表和检查器。检查器只需 Python 3.9+，不安装依赖、不联网，也不改写文件。

```yaml
minimum_model_class: strong-agentic-coding-model
optimized_for: [gpt-5.6-sol, claude-opus, gemini, stronger-successor-models]
weak_model_compatibility: best-effort
```

## 入口与适用范围

中文技术说明、操作步骤、接口文档的撰写、改写或检查任务使用本 Skill。普通短对话、纯代码修改、营销文案、文学叙事、法律原文和引用原文不自动触发。用户明确指定的文体与范围优先。

直接调用归一化为 `task-wizard+route_modifier=simplified-technical-chinese`。已有 Wizard 任务复用当前 Scope、Policy 和 Verification Gate，不新建生命周期，不要求用户选择内部能力。
本 Skill 提供术语、句式和只读检查；Wizard 的自然表达负责叙述与保真，两者按任务组合。

输入是待检查文本、用户指定的文件，或有事实来源的技术写作要求。输出形式沿用任务约定：聊天正文留在回复中，文件写到用户指定位置；不为了检查额外创建文稿。检查器的相对路径以调用时的工作目录为准，运行前不要切换到 Skill 目录。

## 使用固定规则

撰写或改写前按文稿类型读取 [规范](scripts/vendor/规范.md) 中适用的章节。术语选词、发现处理时读取 [词表](scripts/vendor/词表.md) 对应条目。仅需诊断已有文本时可先运行检查器；不要在普通任务中加载完整上游源码或升级材料。

- 原样保留代码、命令、路径、字段名、协议值及引用原文。检查器会跳过代码块、行内代码、YAML front matter 和部分标记；这不等于它验证了被跳过的内容。
- 事实、数字、单位、阈值、范围端点、条件、否定和确定性不得为了清除提示而改写。含义不明时保留原文并标明待核对项，不猜测数值或删除限制。
- 检查器不能判断事实、业务逻辑和术语含义。逐条确认发现，允许说明误报和保留理由；禁止无条件替换词表中的词。
- 不把 secret、token 或私有会话材料写入文稿与诊断日志。检查和改写仅覆盖当前任务授权的输入；仓库外写入及发布继续服从 Wizard 授权边界。

## 只读检查

下文 `<skill-dir>` 为本文件所在的真实目录。所有上游参数均原样转发；用 `--help` 查询完整参数。

```bash
python3 "<skill-dir>/scripts/check.py" docs/说明.md
python3 "<skill-dir>/scripts/check.py" --json --kind 操作 docs/安装.md
python3 "<skill-dir>/scripts/check.py" --kind 描述 - <<'STC_TEXT'
服务每 30 秒保存一次状态。
STC_TEXT
```

stdout 输出行号、规则号、级别和说明；`--json` 输出 `findings`、`必须` 和 `建议`。默认有发现仍退出 0。`--strict` 仅在存在【必须】发现时退出 1，**不表示执行规范中的全部规则**；【建议】发现仍退出 0。缺失输入、读取失败和参数错误属于执行失败，不能解释为没有发现。

用户需要严格文稿审查时，按规范核对脚本未覆盖的条目。禁止把 CLI 的 `--strict` 当作完整严格模式，也不要把发现数或退出码变成项目验收门禁。上游发现是诊断证据；内容验收仍由当前任务的 Verification Gate 判断。

## 交付与维护

交付实际文稿和简短检查结果；有文件时给出文件链接。记录真实命令、退出码、【必须】/【建议】数量及保留项。未运行检查写 `unverified`；读取或执行失败报告原始错误，按实际结果写 `blocked` / `partial`。脚本零发现不代表事实正确、全部规范合规或项目验收通过。

最低安装自检：`python3 <skill-dir>/scripts/selftest.py`。它验证真实诊断、文件与标准输入、退出码、代码保护、只读行为和独立复制安装，并运行随包携带的上游测试。未运行的平台测试必须如实标记 `unverified`。

安装、升级或来源核对时，按 [Context Pointer](../registry/context-pointers.json) 的 `load_when` 读取 [upstream.md](references/upstream.md)。上游规范、词表和脚本由同一快照流程更新，不直接修改 `scripts/vendor/`。本地入口与适配器独立维护；行为收益和使用指标为 `not_measured`。
