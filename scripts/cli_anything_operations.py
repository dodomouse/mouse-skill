"""Repository entry point for the bundled CLI-Anything implementation."""
from importlib.machinery import SourceFileLoader
from pathlib import Path
import sys
import types

sys.dont_write_bytecode = True
source_path = Path(__file__).resolve().parents[1] / "wuyong-task-wizard/internal-runtime/cli-anything-integration/operations.py"
loader = SourceFileLoader("_wuyong_cli_anything_operations", str(source_path))
module = types.ModuleType(loader.name)
module.__file__ = str(source_path)
sys.modules[loader.name] = module
exec(compile(loader.get_source(loader.name), str(source_path), "exec"), module.__dict__)

if __name__ == "__main__":
    raise SystemExit(module.main())
