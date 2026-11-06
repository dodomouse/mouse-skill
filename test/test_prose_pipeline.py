"""Expose the shipped pipeline behavior suite to repository discovery."""
from pathlib import Path
import importlib.util
import unittest

p = Path(__file__).resolve().parents[1] / 'wuyong-less-ai-tone/scripts/pipeline_selftest.py'
spec = importlib.util.spec_from_file_location('shipped_prose_pipeline_selftest', p)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
PipelineTests = module.PipelineTests

if __name__ == '__main__':
    unittest.main()
