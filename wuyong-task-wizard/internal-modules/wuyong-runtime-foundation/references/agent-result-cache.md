# Agent Result Cache

agent result cache stores structured worker and verifier results as evidence inputs.

Default backend: `<ARTIFACT_ROOT>/aiskill-runtime/runtime.sqlite`.

Raw result files belong under `<ARTIFACT_ROOT>/aiskill-runtime/agent-results/`.

Cache entry 必须带 run/work-unit/assignment/agent/result reference 绑定。Cache lookup 可以减少重复工作，但它始终只是 evidence input，不能直接代表 done、verified、tests passed、ready to publish 或 safe to merge。
