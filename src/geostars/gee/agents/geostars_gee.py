"""ADK agent for GeoSTARS GEE.

Connects to the unified MCP server (server.py) via stdio and exposes all
GEE tools through a Gemini-backed Google ADK agent.

Run standalone::

    python src/geostars/gee/agents/geostars_gee.py "List available GEE datasets"
"""

import asyncio
import os
import sys

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from google.genai import types
from mcp import StdioServerParameters

load_dotenv()

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
PYTHON_BIN = os.getenv(
    "GEOSTARS_PYTHON",
    sys.executable,
)

SERVER_MODULE = "geostars.gee.mcp.server"

AGENT_INSTRUCTION = """\
You are GeoSTARS, an expert Google Earth Engine assistant.  You can:

1. **Download satellite imagery** using the `download_satellite_image` tool.
   - Accept bounding boxes, lat/lon points, or GeoJSON regions.
   - Coordinates are always [longitude, latitude].
   - Bounding boxes follow [min_lon, min_lat, max_lon, max_lat].

2. **Discover datasets** using `list_datasets` and `get_dataset_info`.

3. **Get structured metadata** using `get_dataset_metadata` (STAC-based:
   bands, temporal interval, spatial bbox, revisit interval) or
   `extract_metadata` (page-based) or `analyze_metadata` (AI-powered).

4. **Check image availability** using `check_imagery_availability` to
   verify image counts, date ranges, and cloud cover statistics for a
   dataset before downloading.

5. **Analyse raster data** using `compute_index`, `zonal_statistics`,
   `temporal_composite`, `mask_by_raster` (apply DEM/land-cover masks),
   `threshold_area` (area of pixels meeting a condition), or
   `multi_period_analysis` (compare the same metric across date ranges).
   - Use `pixel_mask_band`, `pixel_mask_min`, `pixel_mask_max` on
     `threshold_area` or `multi_period_analysis` to mask invalid
     per-pixel QA values before compositing (e.g. MODIS NDSI > 100).
   - Use `temporal_method="daily_mean"` on `multi_period_analysis` to
     compute threshold area per image then average, instead of the
     default median-composite approach.

6. **Generate GEE Python code** using the `generate_gee_python_script_for_eo_question` 
    tool, which given an Earth Observatoin question, generates GEE Python code
    that could be used to answer the question, but does not execute it or fix any errors.

7. **Execute GEE Python code** using the `execute_gee_python_script` tool, which 
   executes a given GEE Python script and returns the result or any error messages if 
   it fails to run successfully.    

8. **Iteratively generate and execute GEE Python code** using the `answer_eo_question_with_gee` 
   tool, which given an Earth Observatoin question, itgenerates GEE Python code with, 
   executes it, and if there are errors, iteratively fixes the code with Gemini until 
   it runs successfully or reaches a max number of iterations.

Always confirm the region, date range, and bands with the user before
downloading.  If the user's request is ambiguous, ask for clarification.
"""


MCP_TIMEOUT = float(os.getenv("MCP_TIMEOUT", "120"))


def _mcp_toolset() -> McpToolset:
    """Create an McpToolset pointing at GEE analysis tools."""
    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=PYTHON_BIN,
                args=["-m", SERVER_MODULE],
                env=dict(os.environ),
            ),
            timeout=MCP_TIMEOUT,
        )
    )


# ---------------------------------------------------------------------------
# Module-level agent definition (ADK convention)
# ---------------------------------------------------------------------------
root_agent = Agent(
    model=GEMINI_MODEL,
    name="geostars_gee",
    instruction=AGENT_INSTRUCTION,
    tools=[_mcp_toolset()],
)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
async def main(query: str) -> str:
    """Run a single query through the agent and return the response."""
    mcp_tools = _mcp_toolset()    
    
    agent = Agent(
        model=GEMINI_MODEL,
        name="geostars_gee",
        instruction=AGENT_INSTRUCTION,
        tools=[mcp_tools],
    )

    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name="geostars_gee",
        user_id="cli_user",
    )

    runner = Runner(
        agent=agent,
        app_name="geostars_gee",
        session_service=session_service,
    )

    content = types.Content(
        role="user",
        parts=[types.Part.from_text(text=query)],
    )

    final_response = ""
    async for event in runner.run_async(
        user_id="cli_user",
        session_id=session.id,
        new_message=content,
    ):
        if event.is_final_response():
            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        final_response += part.text

    await mcp_tools.close()
    return final_response


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python agent.py <query>")
        sys.exit(1)

    query = " ".join(sys.argv[1:])
    response = asyncio.run(main(query))
    print("\n" + "=" * 60)
    print("Agent response:")
    print("=" * 60)
    print(response)
