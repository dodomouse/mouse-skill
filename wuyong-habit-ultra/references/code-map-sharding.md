# Code Map Sharding

仓库级 code map 只有在分片可独立读取、证据边界清楚且没有共享写状态时才并行。

每个分片必须声明：

- `work_unit_id`；
- `owned_paths` 或只读 scope；
- `dependencies`；
- 独立 Acceptance；
- `result_reference`；
- integration owner。

重叠路径、公共图谱写入、共享索引更新和最终合并必须串行。分片数量只由实际边界决定，不为达到 Agent 数而拆分。

无法真实委派时由当前 Agent 依次处理分片；只有 `real_parallel_required=true` 才阻断。
