"""Make the repository root importable when pytest runs from anywhere.

With this file present, `pytest` (or `python -m pytest`) can `import ingest`
without needing an editable install. Run tests from the repo root:

    python -m pytest -q
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
