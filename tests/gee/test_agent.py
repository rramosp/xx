"""Tests for geostars.gee.agents.geostars_gee module (was gee.agent).

These tests verify configuration, the McpToolset factory, and the agent
instruction content.  ADK / Gemini calls are mocked since they require
network access and API keys.
"""

import importlib
import os
import sys
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _reload_agent():
    """Reload the agent module so env-var changes take effect."""
    import geostars.gee.agents.geostars_gee as mod

    importlib.reload(mod)
    return mod


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


class TestConfiguration:
    """Agent configuration values."""

    def test_default_model(self):
        env = {k: v for k, v in os.environ.items() if k != "GEMINI_MODEL"}
        with patch.dict("os.environ", env, clear=True):
            mod = _reload_agent()
            assert mod.GEMINI_MODEL == "gemini-2.0-flash"

    def test_custom_model_from_env(self):
        with patch.dict("os.environ", {"GEMINI_MODEL": "gemini-1.5-pro"}):
            mod = _reload_agent()
            assert mod.GEMINI_MODEL == "gemini-1.5-pro"

    def test_server_module_is_dotted_path(self):
        import geostars.gee.agents.geostars_gee as mod

        assert all(part.isidentifier() for part in mod.SERVER_MODULE.split("."))

    def test_server_module_points_to_server_package(self):
        import geostars.gee.agents.geostars_gee as mod

        assert mod.SERVER_MODULE == "geostars.gee.mcp.server"

    def test_python_bin_default(self):
        env = {k: v for k, v in os.environ.items() if k != "GEOSTARS_PYTHON"}
        with patch.dict("os.environ", env, clear=True):
            mod = _reload_agent()
            assert "python" in mod.PYTHON_BIN


# ---------------------------------------------------------------------------
# McpToolset factory
# ---------------------------------------------------------------------------


class TestMcpToolsetFactory:
    """Tests for _mcp_toolset helper."""

    def test_returns_mcp_toolset_instance(self):
        from google.adk.tools.mcp_tool import McpToolset
        import geostars.gee.agents.geostars_gee as mod

        result = mod._mcp_toolset()
        assert isinstance(result, McpToolset)

    def test_connection_params_use_stdio(self):
        from google.adk.tools.mcp_tool.mcp_session_manager import (
            StdioConnectionParams,
        )
        import geostars.gee.agents.geostars_gee as mod

        with patch("geostars.gee.agents.geostars_gee.McpToolset") as MockToolset:
            mod._mcp_toolset()
            call_kwargs = MockToolset.call_args.kwargs
            params = call_kwargs["connection_params"]
            assert isinstance(params, StdioConnectionParams)

    def test_connection_params_point_to_server(self):
        import geostars.gee.agents.geostars_gee as mod

        with patch("geostars.gee.agents.geostars_gee.McpToolset") as MockToolset:
            mod._mcp_toolset()
            params = MockToolset.call_args.kwargs["connection_params"]
            assert params.server_params.args == ["-m", mod.SERVER_MODULE]


# ---------------------------------------------------------------------------
# root_agent
# ---------------------------------------------------------------------------


class TestRootAgent:
    """Tests for the module-level root_agent."""

    def test_root_agent_exists(self):
        import geostars.gee.agents.geostars_gee as mod

        assert hasattr(mod, "root_agent")

    def test_agent_instruction_mentions_tools(self):
        import geostars.gee.agents.geostars_gee as mod

        instr = mod.AGENT_INSTRUCTION
        assert "download_satellite_image" in instr
        assert "list_datasets" in instr
        assert "extract_metadata" in instr
        assert "analyze_metadata" in instr

    def test_agent_instruction_coordinate_order(self):
        import geostars.gee.agents.geostars_gee as mod

        instr = mod.AGENT_INSTRUCTION
        assert "longitude, latitude" in instr

    def test_agent_instruction_mentions_get_dataset_info(self):
        import geostars.gee.agents.geostars_gee as mod

        assert "get_dataset_info" in mod.AGENT_INSTRUCTION


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


class TestMainCLI:
    """Tests for the async main() function."""

    @pytest.mark.asyncio
    async def test_main_returns_response(self):
        mock_event = MagicMock()
        mock_event.is_final_response.return_value = True
        mock_part = MagicMock()
        mock_part.text = "test response"
        mock_event.content.parts = [mock_part]

        async def fake_run_async(**kwargs):
            yield mock_event

        mock_session = MagicMock()
        mock_session.id = "test-session-id"

        async def fake_create_session(**kwargs):
            return mock_session

        async def fake_close():
            pass

        with (
            patch("geostars.gee.agents.geostars_gee.McpToolset") as MockToolset,
            patch("geostars.gee.agents.geostars_gee.Agent") as MockAgent,
            patch("geostars.gee.agents.geostars_gee.Runner") as MockRunner,
            patch("geostars.gee.agents.geostars_gee.InMemorySessionService") as MockSvc,
        ):
            MockToolset.return_value.close = fake_close
            MockSvc.return_value.create_session = fake_create_session
            MockRunner.return_value.run_async = fake_run_async

            import geostars.gee.agents.geostars_gee as mod

            result = await mod.main("test query")

        assert result == "test response"

    @pytest.mark.asyncio
    async def test_main_calls_close(self):
        close_called = False

        async def fake_run_async(**kwargs):
            return
            yield

        mock_session = MagicMock()
        mock_session.id = "sid"

        async def fake_create_session(**kwargs):
            return mock_session

        async def fake_close():
            nonlocal close_called
            close_called = True

        with (
            patch("geostars.gee.agents.geostars_gee.McpToolset") as MockToolset,
            patch("geostars.gee.agents.geostars_gee.Agent"),
            patch("geostars.gee.agents.geostars_gee.Runner") as MockRunner,
            patch("geostars.gee.agents.geostars_gee.InMemorySessionService") as MockSvc,
        ):
            MockToolset.return_value.close = fake_close
            MockSvc.return_value.create_session = fake_create_session
            MockRunner.return_value.run_async = fake_run_async

            import geostars.gee.agents.geostars_gee as mod

            await mod.main("test")

        assert close_called
