# Business Knowledge selftests

Run the deterministic dependency, evidence, coverage, incremental, Graph IR and
HTML projection checks with:

```bash
python3 wuyong-business-knowledge/scripts/business_knowledge_selftest.py
```

The test uses only temporary directories and synthetic opened-source metadata;
it does not modify Business Map fixtures or perform network access.
