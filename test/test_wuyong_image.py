"""Repository discovery for the independent image-runtime boundary suite."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "wuyong-image/scripts"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location("wuyong_image_boundary_tests", SCRIPTS / "selftest.py")
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("image boundary tests are unavailable")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
ImageTests = MODULE.ImageTests
