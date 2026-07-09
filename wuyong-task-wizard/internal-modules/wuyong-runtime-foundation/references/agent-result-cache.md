# Agent Result Cache

agent result cache stores structured worker and verifier results as evidence inputs.

Default backend: `<ARTIFACT_ROOT>/aiskill-runtime/runtime.sqlite`.

Raw result files belong under `<ARTIFACT_ROOT>/aiskill-runtime/agent-results/`.

Cache lookup can reduce repeated work, but cannot directly represent done, verified, tests passed, ready to publish or safe to merge.
