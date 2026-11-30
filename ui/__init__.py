"""Streamlit pages for the defect detection pipeline.

Makes the module1/2/3 scripts importable (they are plain folders, not packages) before any page
imports them.
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
for _p in (_ROOT / "module1", _ROOT / "module2", _ROOT / "module3"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
