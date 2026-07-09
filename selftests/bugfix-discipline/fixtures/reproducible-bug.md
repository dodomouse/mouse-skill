# Reproducible Bug Fixture

Bug: zero discount is treated as missing and returns a zero total.

Reproduction:

```bash
python3 -m pytest tests/test_totals.py::test_zero_discount
```

Minimal failing input:

```text
calculate_total(price=100, discount=0)
expected: 100
actual: 0
```

Allowed paths:

- `src/totals.py`
- `tests/test_totals.py`
