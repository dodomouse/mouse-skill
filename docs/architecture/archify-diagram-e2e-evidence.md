# Archify Diagram Integration E2E Evidence

Status: accepted development-environment evidence for the Diagram Capability 0.2 refactor

Run ID: `final-20260820-012554`

Run window: `2026-08-19T17:25:55.071059+00:00` to `2026-08-19T17:26:05.126200+00:00`
(`2026-08-20 01:25:55` to `01:26:05` Asia/Shanghai)

## Scope and integrity

- Independent engine: Archify `2.15.0`, configured from the development checkout at
  `D:\workspace\archify\archify`; this path is test configuration, not a production default.
- Archify repository HEAD before and after: `82e63c9ec3cc169b87d2829faae061f3dac8dba1`.
- Archify porcelain status before and after: empty; the E2E did not modify the independent repo.
- Quality profile: `showcase`; visual-check used the existing Chrome executable while all
  profiles, temp data, caches, artifacts, and evidence were redirected under `D:\codex`.
- Runner exit code: `0`; summary: `2/2 pass`, `0 failed`.

The accepted raw evidence is:

```text
D:\codex\mouse-skill-final\real-e2e-v2\output\final-20260820-012554\archify-e2e-evidence.json
bytes: 66075
sha256: d7e0618ee714a2e00aba3840aa639a8ddc2920c7f9a3b12fa593a889066cb428
```

The raw file retains the complete opaque Archify receipts, DiagramResults, commands, checks,
and recomputed artifact identities. This document projects only the stable evidence needed for
review; it does not copy Archify's receipt schema into mouse-skill.

Contract identities bound by that evidence:

| Contract | Bytes | SHA-256 |
| --- | ---: | --- |
| `scripts/diagram_capability.py` | 70720 | `de53e22f7a98cf11e33eba8f491bd7185f1fd040c5d95817321e31cb3834054f` |
| `templates/diagram-result.schema.json` | 12289 | `88144af7a2888228bf390acfa690dca086fa8587501d5965a23de14ce1cc8996` |
| `selftests/run_archify_e2e.py` | 33209 | `25e4bb6dcb6f3b319ceb92b7e45efc977286b16f3b0bec5ae46ac45dbcdf2245` |

## Invocation

The opt-in runner was invoked with an explicit independent root and D-drive storage:

```text
py -3 -B wuyong-task-wizard/internal-modules/wuyong-diagram-designer/selftests/run_archify_e2e.py
  --archify-root D:\workspace\archify\archify
  --chrome C:\Program Files\Google\Chrome\Application\chrome.exe
  --temp-root D:\codex\mouse-skill-final\real-e2e-v2\temp
  --output-root D:\codex\mouse-skill-final\real-e2e-v2\output
  --run-id final-20260820-012554
  --quality showcase
  --timeout-seconds 240
```

For each case the runner created a minimal Typed Source, called the public Diagram Capability
CLI, validated the Result schema, recomputed all output identities, and checked 58 assertions.

## Case 1: architecture

Result: facade exit `0`; `adapter_status=SUCCESS`; backend `archify` `2.15.0`; lossless class A
route; 58/58 checks; no errors.

Public engine phases:

| Phase | Exit | Receipt | Stdout/receipt SHA-256 |
| --- | ---: | --- | --- |
| `validate architecture <source> --quality showcase --json` | 0 | schema 1, `ok=true` | `1ad5e2e89dbb37cb6846dbe12e078f206ff4b31a50d3a691466996e9810510ca` |
| `deliver architecture <source> <architecture.html> --quality showcase --json` | 0 | schema 1, `ok=true` | `24b5c05331509016d390e4905a3de086f148e7be99f047574413a71167b6e158` |
| `visual-check <architecture.html> --json` | 0 | schema 1, `ok=true`, `status=pass` | `715259a0e6ffea6c74f039b1d0eb512e648710826d9d284a223e092a879c3b8e` |

Recomputed artifacts:

| Role | Bytes | SHA-256 |
| --- | ---: | --- |
| delivered HTML | 637687 | `381b1b632d6421662189d80f82d48f04157cb6bbe2d13620bb96f3cf9aa0cb92` |
| visual receipt | 3638 | `715259a0e6ffea6c74f039b1d0eb512e648710826d9d284a223e092a879c3b8e` |
| contact sheet | 1882 | `64b03769aeb415a63eb0658f111092662ed9e97490cb32680887ce699afb2eb1` |
| 1440x900 light | 39279 | `82278d6dd5b487b915179778b0d10362510dd9e522ed8a116da9e6be22f1ada1` |
| 1440x900 dark | 44740 | `4c6362f4ac70a026aa085882a844bc74ccdc71e8b810cb3a8da435b4b40cfc5b` |
| 2048x1320 light | 56537 | `e175ea22ff3cb0cadeca448fac3cbd861caef80e1745ddf4d3b92d712f61824e` |
| 2048x1320 dark | 56243 | `f5e5eb73d3ba54b9a568466903ffa8aa403d426cc2a590e7b69eaa7e18259a39` |

Automated containment/capture passed, while the engine receipt correctly retained
`visualReview=pending`.

## Case 2: workflow

Result: facade exit `0`; `adapter_status=SUCCESS`; backend `archify` `2.15.0`; lossless class A
route; 58/58 checks; no errors.

Public engine phases:

| Phase | Exit | Receipt | Stdout/receipt SHA-256 |
| --- | ---: | --- | --- |
| `validate workflow <source> --quality showcase --json` | 0 | schema 1, `ok=true` | `3ab5ccfd6aab5f49020d6f7100fd0f14803bb877422885f0e803c89a6b30eee5` |
| `deliver workflow <source> <workflow.html> --quality showcase --json` | 0 | schema 1, `ok=true` | `a3b409d93bfcf719ff2b8c1fe70535b5c24805948430fc848fedc245871ad1a4` |
| `visual-check <workflow.html> --json` | 0 | schema 1, `ok=true`, `status=pass` | `daf657a0e48d9469ca40d9a25d2ac6fbee0b4867a0c1ee8a4c90bcb8c95d5ce5` |

Recomputed artifacts:

| Role | Bytes | SHA-256 |
| --- | ---: | --- |
| delivered HTML | 637291 | `625516b03e13029f2bcbc1d9b70d1e98fbfa209694b2d065374ed7c12669bdc9` |
| visual receipt | 3602 | `daf657a0e48d9469ca40d9a25d2ac6fbee0b4867a0c1ee8a4c90bcb8c95d5ce5` |
| contact sheet | 1858 | `2c4bf4a13bbe71bd9a5412f1b1e4536aeba58dbc52da61a2ed2402f848c1f65d` |
| 1440x900 light | 43360 | `720de44ec1d86810fb81b7f7962ae766a2687c9c1dccf420598e1745476e8fa6` |
| 1440x900 dark | 42139 | `e10747a08ecf38cc782d850b32573ff539aec2a18a846ce64cd0bf3e2a27626c` |
| 2048x1320 light | 55326 | `2317f9104e026a973889f8034d93742f5c34fcf6dd0b5e84b6c5b5c5264f7354` |
| 2048x1320 dark | 54551 | `002adabe2b06dc73b650f436b75d418948c9fd4d81f43b669bb31caef423c1df` |

Automated containment/capture passed, while the engine receipt correctly retained
`visualReview=pending`.

## Verification boundary

Both successful DiagramResults contain:

```text
engine_evidence.status = pass
task_verification.authority = wuyong-verification-gate
task_verification.status = not_evaluated
task_verification.acceptance_ids = []
task_verification.evidence_ids = []
```

Therefore this evidence proves the two diagram artifacts passed the configured Archify
validate/deliver/visual-check contract. It deliberately does not claim that the diagram content
is true of a real system and does not establish mouse-skill task completion by itself.
