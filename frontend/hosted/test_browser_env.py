"""Run the engine test suite as the browser build sees it: pydantic and PIL replaced by the
pure-Python stand-ins in hosted/pyshim, and numpy / scipy / pydantic_core / PIL made unimportable.
Usage (from backend/):  python ../frontend/hosted/test_browser_env.py [pytest args]"""
import importlib.abc
import sys
from pathlib import Path

SHIM = Path(__file__).parent / "pyshim"
BLOCK = ("numpy", "scipy", "pydantic_core", "PIL")


class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        top = name.split(".")[0]
        if top in BLOCK and not (top == "PIL" and path is None and False):
            if top == "PIL":
                return None      # let the shim on sys.path satisfy PIL
            raise ImportError(f"{name} is not available in the browser build")
        return None


for m in [m for m in sys.modules if m.split(".")[0] in BLOCK + ("pydantic",)]:
    del sys.modules[m]
sys.path.insert(0, str(SHIM))
sys.meta_path.insert(0, Block())
import pydantic  # noqa: E402
assert pydantic.__version__ == "2-shim", pydantic.__file__
import pytest  # noqa: E402
sys.exit(pytest.main(sys.argv[1:] + ["-q", "-p", "no:cacheprovider",
                                     "--ignore=tests/test_api.py", "--ignore=tests/test_api_phase10.py",
                                     "-k", "not api and not scipy and not endpoint"]))
