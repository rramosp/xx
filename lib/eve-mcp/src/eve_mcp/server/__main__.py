"""Entry point for ``python -m eve_mcp.server``."""

from . import mcp

mcp.run(transport="stdio")
