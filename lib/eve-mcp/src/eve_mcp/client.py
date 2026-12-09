"""MCP client for the EVE server (server via stdio)."""

from __future__ import annotations

import json
from contextlib import AsyncExitStack
from typing import Any
import os

from mcp import (  # pylint: disable=wrong-import-order
    ClientSession,
    StdioServerParameters,
)
from mcp.client.stdio import stdio_client  # pylint: disable=wrong-import-order

from .config import PYTHON_BIN, SERVER_MODULE, PYTHON_PATH

class EVEToolError(RuntimeError):
    """Raised when the MCP server returns an error for a tool call."""


class EVEMCPClient:
    """Async context manager wrapping an MCP stdio session.

    Usage::

        async with EVEMCPClient() as eve:
            health = await eve.check_health()
            answer = await eve.query("What is Earth Observation?")
    """

    def __init__(self) -> None:
        self._session: ClientSession | None = None
        self._stack: AsyncExitStack | None = None

    async def __aenter__(self) -> EVEMCPClient:
        params = StdioServerParameters(
            command=PYTHON_BIN,
            args=["-m", SERVER_MODULE],
            env={**os.environ, "PYTHONPATH": PYTHON_PATH},
        )
        stack = AsyncExitStack()
        self._stack = await stack.__aenter__()
        read, write = await stack.enter_async_context(stdio_client(params))
        session = ClientSession(read, write)
        self._session = await stack.enter_async_context(session)
        await self._session.initialize()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        if self._stack is not None:
            await self._stack.__aexit__(exc_type, exc_val, exc_tb)
            self._stack = None
        self._session = None

    @staticmethod
    def _parse_result(result: Any) -> Any:
        """Extract JSON from a tool result, raising on server errors."""
        text = result.content[0].text
        if result.isError:
            raise EVEToolError(text)
        return json.loads(text)

    async def query(
        self,
        question: str,
        collections: str = "eve-public",
        k: int = 5,
    ) -> dict:
        """Call ``query_eve`` on the MCP server."""
        assert self._session is not None, "Use as async context manager"
        result = await self._session.call_tool(
            "query_eve",
            {
                "question": question,
                "collections": collections,
                "k": k,
            },
        )
        return self._parse_result(result)

    async def extract_factuality_issues(self, question: str, python_code: str) -> str:

        """Call ``extract_factuality_issues`` on the MCP server."""
        assert self._session is not None, "Use as async context manager"
        result = await self._session.call_tool(
            "extract_factuality_issues",
            {
                "question": question,
                "python_code": python_code
            },
        )
        return self._parse_result(result)


    async def list_collections(self) -> list:
        """Call ``list_eve_collections`` on the MCP server."""
        assert self._session is not None, "Use as async context manager"
        result = await self._session.call_tool("list_eve_collections", {})
        return self._parse_result(result)

    async def check_health(self) -> dict:
        """Call ``check_eve_health`` on the MCP server."""
        assert self._session is not None, "Use as async context manager"
        result = await self._session.call_tool("check_eve_health", {})
        return self._parse_result(result)
