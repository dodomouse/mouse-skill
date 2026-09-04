#!/usr/bin/env python3
"""启动继承输出管道的子进程后退出，用于验证完整进程树收口。"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--request", required=True)
parser.add_argument("--output", required=True)
args = parser.parse_args()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"], shell=False)
Path(args.output).write_text(json.dumps({"child_pid": child.pid, "nodes": [], "edges": []}), encoding="utf-8")
