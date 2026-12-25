# SPDX-License-Identifier: GPL-3.0-or-later
"""Read renderer and device availability without rendering or changing user settings."""
from pathlib import Path
import json
import runpy


if __name__ == "__main__":
    stage = runpy.run_path(str(Path(__file__).resolve().with_name("stage.py")))
    _, output = stage["arguments"]()
    result = stage["capabilities"]()
    with (output / "capabilities.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False)
