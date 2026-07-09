# Profiles

Profiles provide reusable variables for prompt pack rendering.

Example usage:

```bash
python3 scripts/validate_profile.py profiles/examples/local-dry-run.example.json
python3 scripts/render_prompt_pack.py --name playdown-plan-only --profile profiles/examples/local-dry-run.example.json --var BIG_TASK="Synthetic plan-only task"
```

Only local dry-run example profiles belong in this repository. Real project profiles should live outside this repository and must not include secrets, real private paths, customer data, or restricted material committed to `aiskill`.

Profiles never enable automatic commit or push by default, and they must keep raw evidence out of Markdown-only context.

The active profile example set is intentionally minimal:

- `profiles/examples/local-dry-run.example.json`

Validate the profile contract with:

```bash
python3 scripts/run_profile_selftest.py
```
