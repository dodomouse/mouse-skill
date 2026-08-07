# Legacy input normalization

唯一机器源：`../internal-modules/legacy-invocation-map.json`。

旧名称只转换为内部偏好或 route modifier：不登记、不安装、不读取被删除 Skill/Module、不创建 runtime artifact、不增加确认，也不输出旧流程。删除期限与 telemetry-free deprecation note 同样只维护在该 JSON。

`Superpowers` 归一化为：

```yaml
legacy_request: superpowers
normalized_to: wizard-strict-execution
external_provider_called: false
```
