"""Lets `pytest` run from the repository root as well as from engine/.

Some older test files import engine modules by bare name (e.g. `import market_engine`).
Putting engine/ on sys.path here makes both invocations behave the same.
"""
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))
