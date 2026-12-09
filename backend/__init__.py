"""FastAPI backend for the defect detection pipeline.

Exposes the module1/2/3 logic (kept as plain scripts) to the React frontend. Importing this package
makes those script folders importable, the same way ui/__init__.py does for Streamlit.
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
for _p in (_ROOT / "module1", _ROOT / "module2", _ROOT / "module3"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
