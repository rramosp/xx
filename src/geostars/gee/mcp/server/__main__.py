"""Entry point for ``python -m geostars.gee.mcp.server``."""

from geostars.gee.mcp.server import mcp

mcp.run(transport="stdio")
