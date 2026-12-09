"""Lightweight path constants — no submodule imports, safe to import anywhere."""
import os as _os

PACKAGE_ROOT = _os.path.dirname(
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
)
DATASETS_DIR = _os.path.join(PACKAGE_ROOT, "datasets")
PYTHON_ROOT = _os.path.join(PACKAGE_ROOT, "src")
PYTHON_PATH = f"{PYTHON_ROOT}:{_os.environ.get('PYTHONPATH', '')}"
