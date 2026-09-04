#!/usr/bin/env python3
"""仅供无网络测试使用的短生命周期 Provider。"""

import argparse
import json
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--request", required=True)
parser.add_argument("--output", required=True)
args = parser.parse_args()
request = json.loads(Path(args.request).read_text(encoding="utf-8"))
capability = request["capability"]
if capability == "symbol-search":
    time.sleep(5)
elif capability == "callers":
    Path(args.output).write_text("{bad", encoding="utf-8")
elif capability == "status":
    print("x" * (2 * 1024 * 1024))
    Path(args.output).write_text(json.dumps({"nodes": [], "edges": []}), encoding="utf-8")
else:
    payload = {
        "nodes": [{"id": "provider:n1", "status": "INFERRED", "label": "Start acquisition", "evidence_ids": ["e1"]}],
        "edges": [], "communities": [{"id": "c1"}], "confidence": [{"value": 0.99}],
        "evidence_observations": [{"id": "e1", "kind": "source-symbol", "locator": "src/service.py:1"}],
    }
    Path(args.output).write_text(json.dumps(payload), encoding="utf-8")
