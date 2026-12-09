"""This file contains module constants."""

import os
import sys
from pathlib import Path

PYTHON_BIN = os.getenv(
    "EVE_MCP_PYTHON",
    sys.executable,
)
SERVER_MODULE = "eve_mcp.server"
PYTHON_PATH = str(Path(__file__).resolve().parent.parent)
PYTHON_PATH += ':'+os.path.join(str(Path(__file__).parent.parent.parent), 'lib', 'eve-api','src')
