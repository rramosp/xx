"""GeoSTARS Google Earth Engine (GEE) package.

Provides a unified MCP server and ADK agent for satellite image download,
dataset discovery, and metadata extraction via Google Earth Engine.
"""

from geostars.gee.mcp.server.auth import setup_gee
from geostars.gee.mcp.client import GEEMCPClient
from geostars.gee.loop import create_geostars_refinement_loop

__all__ = [
    "GEEMCPClient",
    "create_geostars_refinement_loop",
    "setup_gee",
]
