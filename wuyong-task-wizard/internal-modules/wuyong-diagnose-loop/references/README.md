# wuyong-diagnose-loop References

Diagnosis must start from reproduction. If reproduction cannot run, classify the result as `blocked` or `unverified`, not pass.

Failure classification:

- `environment`: runtime, dependency, permission, service, or platform issue.
- `test-fixture`: fixture, seed data, mock, clock, or setup issue.
- `product-bug`: public behavior violates acceptance.
- `autotest-bug`: test harness or assertion is wrong.
- `unknown`: not enough evidence yet.

Every hypothesis must have an observation plan. Instrumentation must be removable and should not leave unrelated debug output.

Additional references:

- `web-diagnostics.md`: browser UI, local web app, SPA, selector, timing, server lifecycle, console, network, HAR, screenshot, and auth-state diagnostics.
