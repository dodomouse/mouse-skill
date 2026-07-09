# Control Semantics

## Control Semantics Table

每个控件至少记录：

- Page / Route
- Component
- Control Label
- Control Type
- Locator Hint
- Business Meaning
- Business Object
- User Action
- Preconditions
- Expected Result
- Related API / State
- Source Evidence
- Confidence: verified / likely / unverified

判断规则：

- `verified`：源码、文档、测试或用户确认直接支持。
- `likely`：多个弱证据一致，但没有直接确认。
- `unverified`：只有名称猜测、上下文不足或存在冲突证据。

不要把控件文案、接口名称或字段名直接当成最终业务事实；必须记录证据和置信度。
