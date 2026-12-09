"""GeoSTARTS - Earth observation tools with GenAI."""
from geostars._paths import DATASETS_DIR, PACKAGE_ROOT, PYTHON_PATH, PYTHON_ROOT

from geostars.gee.mcp.client import GEEMCPClient
from geostars.validation import ValidationPipeline, run_pipeline

__all__ = [
    "DATASETS_DIR",
    "GEEMCPClient",
    "PACKAGE_ROOT",
    "PYTHON_PATH",
    "PYTHON_ROOT",
    "ValidationPipeline",
    "run_pipeline",
]
