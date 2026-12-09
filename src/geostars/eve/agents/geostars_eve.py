"""ADK agent for GeoSTARS EVE.

Connects to the EVE MCP server via stdio and exposes all EVE tools
through a Gemini-backed Google ADK agent.

Run standalone::

    python src/geostars/eve/agents/geostars_eve.py "What is Earth Observation?"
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
SERVER_MODULE = "geostars.eve.mcp.server"

AGENT_INSTRUCTION = """\
You are GeoSTARS-EVE, an expert Earth Observation assistant powered by
the EVE (Earth Virtual Expert) retrieval-augmented generation system.

You can:

1. **Query the EVE knowledge base** using the ``query_eve`` tool.
   - Ask questions about Earth Observation, remote sensing, satellite
     missions, climate science, and related topics.
   - Specify one or more document collections to search.
   - Adjust the number of retrieval chunks (*k*) for more or fewer
     supporting passages.

2. **List available document collections** using
   ``list_eve_collections`` to discover what knowledge bases are
   available.

3. **Check service health** using ``check_eve_health`` to verify the
   EVE API is reachable.

When answering questions, always cite the sources returned by EVE.
If the user's question is ambiguous, ask for clarification.
"""

MCP_TIMEOUT = float(os.getenv("MCP_TIMEOUT", "120"))


def _mcp_toolset() -> McpToolset:
    """Create an McpToolset pointing at the EVE MCP server."""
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
    name="geostars_eve",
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
        name="geostars_eve",
        instruction=AGENT_INSTRUCTION,
        tools=[mcp_tools],
    )

    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name="geostars_eve",
        user_id="cli_user",
    )

    runner = Runner(
        agent=agent,
        app_name="geostars_eve",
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


async def query_geostars(query: str) -> list[dict]:
    """Run a query through the GeoSTARS EVE agent.

    Convenience wrapper that handles MCP toolset lifecycle,
    ADK Runner setup, and session management.

    Args:
        query: The question or instruction for the EVE agent.

    Returns:
        List of event dicts, each with ``type`` (one of
        ``"function_call"``, ``"function_response"``, ``"text"``)
        and a ``content`` payload.
    """
    mcp_tools = _mcp_toolset()

    agent = Agent(
        model=GEMINI_MODEL,
        name="geostars_eve",
        instruction=AGENT_INSTRUCTION,
        tools=[mcp_tools],
    )

    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name="geostars_eve",
        user_id="query_user",
    )

    runner = Runner(
        agent=agent,
        app_name="geostars_eve",
        session_service=session_service,
    )

    content = types.Content(
        role="user",
        parts=[types.Part.from_text(text=query)],
    )

    results: list[dict] = []
    async for event in runner.run_async(
        user_id="query_user",
        session_id=session.id,
        new_message=content,
    ):
        if not event.content or not event.content.parts:
            continue
        for part in event.content.parts:
            if part.function_call:
                results.append(
                    {
                        "type": "function_call",
                        "content": {
                            "name": part.function_call.name,
                            "args": part.function_call.args,
                        },
                    }
                )
            elif part.function_response:
                results.append(
                    {
                        "type": "function_response",
                        "content": {
                            "name": part.function_response.name,
                            "response": (part.function_response.response),
                        },
                    }
                )
            elif part.text:
                results.append(
                    {
                        "type": "text",
                        "content": part.text,
                    }
                )

    await mcp_tools.close()
    return results


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python geostars_eve.py <query>")
        sys.exit(1)

    _USER_QUERY = " ".join(sys.argv[1:])
    _response = asyncio.run(main(_USER_QUERY))
    print("\n" + "=" * 60)
    print("Agent response:")
    print("=" * 60)
    print(_response)
