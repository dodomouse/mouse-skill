# CLI-Anything bundled integration

This non-public Wizard runtime contains the real CLI-Anything methodology,
mode instructions, guides, templates and Python utilities, pinned to
`34f519533bc175d2fe287ab8316b0dd99bb9cc43`. It does not require an externally installed
CLI-Anything Skill. `upstream.lock.json` records 21 upstream paths and LF-normalized
UTF-8 SHA-256 values. Every operation verifies those files before using them.
Verification is offline; the lock does not claim remote freshness or authenticate a
simultaneously modified manifest and resource set.

The compatibility version label remains 0.4.0, the latest published release. The
adopted source is the later exact commit above, with Git tree
`a3035343172e0ec8ae0ce39831b2d15dedeb582a`; its plugin manifests do not declare a
new version. This update changes only `skill_generator.py` among the 21 mapped
resources. Its Click metadata extraction uses Python AST parsing to handle nested
decorator arguments and annotations without regex backtracking. The source remains
unmodified in `vendor/scripts/skill_generator.py.source`.

The fixed source is **Apache-2.0**, with its complete root LICENSE preserved at
`vendor/LICENSE`; that commit has no root NOTICE. Upstream content is unmodified,
apart from renaming SKILL.md to `upstream-skill.md`, resource path relocation, and
storing canonical Python text as `.py.source` for protected Windows hosts. The
original copyright notice remains in the license. `operations.py`, the repository
wrapper, local templates and integration tests are original Mouse Skill code.

The complete bundled upstream instructions execute through the native Host and
local operation code, within the existing Wizard lifecycle. Use `resources <mode>` to locate the complete required
methodology and mode instructions. Guides are loaded when needed. Resolve paths
through the returned remapping. References to cloning, installation, publishing,
GUI operation or external access in upstream text do not authorize those actions;
the current user's task, canonical Policy and Scope still govern them.

Run `python -B scripts/cli_anything_operations.py --workspace <root> inventory` from
the repository. The standalone package can instead run `operations.py` directly.
Available operations:

| Operation | Actual implemented behavior |
|---|---|
| `verify` / `inventory` | Check local pin, license, resource digests and budgets; report implemented boundaries. |
| `resources build/refine/test/validate/list` | Return the self-contained full upstream methodology and relevant command/guide paths for the Host model. |
| `build --spec spec.json --output directory` | Generate an explicit-action Click harness connected to a real local Python backend, its default REPL, namespace package, test plan/tests, docs and canonical/packaged Skill. No target code executes at build time. |
| `refine agent-harness --actions actions.json` | Add action mappings and real samples; preserve existing commands/code, regenerate Skill and extend test plan. Does not execute target code. |
| `test agent-harness` | Execute real backend tests with bounded captured output and timeout; append passing development results. Missing backend, changed source or failed tests cannot pass. |
| `validate agent-harness` | Check bounded structure, syntax, explicit mappings, pinned backend and namespace packaging. Structural diagnostics do not grant production acceptance. |
| `list --path directory --depth 4` | Discover generated harnesses and installed package metadata without executing them. |

The native generator handles explicit functions in a single local UTF-8 Python
backend. It is a working adapter generator, not a claim that a generic skeleton
completes an arbitrary GUI app. App-specific source analysis, state/undo semantics,
rendering and truthful preview implementation use the full bundled methodology and
the current Host model. The generator executes the pinned upstream metadata
extractor and, when Jinja2 is already available, its renderer with our truthful
action template. Without Jinja2 it emits original plain documentation instead.
Generated harnesses contain the exact upstream ReplSkin and preview utility; the
latter is a resource for app-specific integration, not an automatic preview engine.

A build spec has `name` (lowercase Python identifier), workspace-local `backend`,
optional `description`, and 1–32 `actions`. Each action declares `name`, a public
backend `function`, typed `arguments` (`str`, `int`, `float`, `bool`) and `sample`:

```json
{
  "name": "calculator",
  "backend": "real_engine.py",
  "actions": [{
    "name": "add",
    "function": "add",
    "arguments": [{"name": "left", "type": "int"}, {"name": "right", "type": "int"}],
    "sample": {"arguments": {"left": 7, "right": 8}, "expected": 15}
  }]
}
```

Samples may declare UTF-8 `files` and `output_files` with relative paths. A string
`{work}` in sample arguments/expected values expands to the test's task-local
temporary directory. Tests assert exact returned JSON and declared file contents.
This is a reproducible sample oracle, not semantic completeness of the application.
Target source is not copied or reimplemented, and its raw-byte digest is pinned.
Moving the entire workspace preserves relative source paths; removing the required
target makes the harness unavailable. Generated Skills and package data are local
artifacts; no host configuration, installation, network operation or GUI is run.

`test` is ordinary task-authorized local code execution. It is **not a security
sandbox**: its timeout kills the direct runner and does not attest isolation of a
malicious process tree. Unknown target/test code must use the task's normal Host
protection and authorization. The existing production audit provider's canonical
Host sandbox and verifier requirements remain unchanged; this runtime cannot pass
that audit with a mock, caller claim or self report. Results explicitly retain
`production_security_audit: unverified` and `production_ready: false`.

Development subprocess tests prefer the installed command if present, otherwise
report a development module invocation. Set `CLI_ANYTHING_FORCE_INSTALLED=1` for
release testing; a missing installed command then fails. No installation is done
automatically. Structural validation and passing development samples leave
installed release, GUI round trip and general application coverage unverified.

Budgets: 512 KiB per source/text file and complete pinned resource set, 32 actions,
12 scalar arguments per action, 32 KiB per sample/action, 200 harness files per
validation, 256 KiB captured test output, timeout 1–120 seconds, discovery depth
0–8 and at most 1,000 directories/100 reported generated or installed entries.
Workspace boundaries and symlink/reparse paths are checked before writes. No
bytecode is emitted by the wrapper or generated backend adapter. The selftest
uses temporary directories only under its task artifact root.

Verification entry: `python -X utf8 -B scripts/run_cli_anything_operations_selftest.py`.
Tests cover actual text-file export, exact JSON, additive real backend refinement,
copy-independent execution, tamper/missing-backend failures, path/budget protection,
non-UTF8-console JSON, no silent installation and truthful unverified audit status.
