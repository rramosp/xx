"""Tests for geostars.gee.auth module."""

import json
import os
import tempfile
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _import_setup_gee():
    """Import setup_gee fresh (module may already be cached)."""
    from geostars.gee.mcp.server.auth import setup_gee

    return setup_gee


# ---------------------------------------------------------------------------
# Level 1: gee-key.json
# ---------------------------------------------------------------------------


class TestLevel1KeyFile:
    """Authentication via gee-key.json service account file."""

    def test_success_with_key_file(self, tmp_path):
        key_file = tmp_path / "gee-key.json"
        key_data = {
            "client_email": "test@test.iam.gserviceaccount.com",
            "project_id": "my-project",
        }
        key_file.write_text(json.dumps(key_data))

        setup_gee = _import_setup_gee()

        with (
            patch("geostars.gee.mcp.server.auth.os.path.exists", return_value=True),
            patch(
                "geostars.gee.mcp.server.auth.os.path.abspath",
                return_value=str(key_file),
            ),
            patch("builtins.open", create=True) as mock_open,
            patch("geostars.gee.mcp.server.auth.json.load", return_value=key_data),
            patch("geostars.gee.mcp.server.auth.ee") as mock_ee,
        ):
            mock_open.return_value.__enter__ = lambda s: s
            mock_open.return_value.__exit__ = MagicMock(return_value=False)

            setup_gee()

            mock_ee.ServiceAccountCredentials.assert_called_once_with(
                "test@test.iam.gserviceaccount.com", str(key_file)
            )
            mock_ee.Initialize.assert_called_once()

    def test_key_file_missing_project_raises(self, tmp_path):
        key_data = {"client_email": "test@test.iam.gserviceaccount.com"}

        setup_gee = _import_setup_gee()

        with (
            patch("geostars.gee.mcp.server.auth.os.path.exists", return_value=True),
            patch(
                "geostars.gee.mcp.server.auth.os.path.abspath",
                return_value="/fake/gee-key.json",
            ),
            patch("builtins.open", create=True) as mock_open,
            patch("geostars.gee.mcp.server.auth.json.load", return_value=key_data),
            patch("geostars.gee.mcp.server.auth.ee") as mock_ee,
            patch.dict(os.environ, {}, clear=True),
        ):
            mock_open.return_value.__enter__ = lambda s: s
            mock_open.return_value.__exit__ = MagicMock(return_value=False)
            # ServiceAccountCredentials will not be called because ValueError
            # is raised first, but the except catches it and falls through.
            # With no GEE_PROJECT, it should raise RuntimeError.
            with pytest.raises(RuntimeError, match="GEE_PROJECT is not set"):
                setup_gee()


# ---------------------------------------------------------------------------
# Level 2: environment variables
# ---------------------------------------------------------------------------


class TestLevel2EnvVars:
    """Authentication via GEE_SERVICE_ACCOUNT + key path env vars."""

    def test_success_with_env_vars(self, tmp_path):
        fake_key = tmp_path / "sa-key.json"
        fake_key.write_text("{}")

        setup_gee = _import_setup_gee()

        env = {
            "GEE_PROJECT": "env-project",
            "GEE_SERVICE_ACCOUNT": "sa@test.iam.gserviceaccount.com",
            "GEE_PRIVATE_KEY_PATH": str(fake_key),
        }

        with (
            patch.dict(os.environ, env, clear=True),
            # Key file does not exist at the standard path
            patch(
                "geostars.gee.mcp.server.auth.os.path.exists",
                side_effect=lambda p: p == str(fake_key),
            ),
            patch(
                "geostars.gee.mcp.server.auth.os.path.abspath",
                return_value="/nonexistent/gee-key.json",
            ),
            patch("geostars.gee.mcp.server.auth.ee") as mock_ee,
        ):
            setup_gee()

            mock_ee.ServiceAccountCredentials.assert_called_once_with(
                "sa@test.iam.gserviceaccount.com", str(fake_key)
            )
            mock_ee.Initialize.assert_called_once_with(
                mock_ee.ServiceAccountCredentials.return_value,
                project="env-project",
            )


# ---------------------------------------------------------------------------
# Level 3: default user credentials
# ---------------------------------------------------------------------------


class TestLevel3DefaultCredentials:
    """Authentication via ee.Initialize with default credentials."""

    def test_success_with_default_credentials(self):
        setup_gee = _import_setup_gee()

        env = {"GEE_PROJECT": "default-project"}

        with (
            patch.dict(os.environ, env, clear=True),
            patch("geostars.gee.mcp.server.auth.os.path.exists", return_value=False),
            patch(
                "geostars.gee.mcp.server.auth.os.path.abspath",
                return_value="/nonexistent/gee-key.json",
            ),
            patch("geostars.gee.mcp.server.auth.ee") as mock_ee,
        ):
            setup_gee()

            mock_ee.Initialize.assert_called_once_with(
                project="default-project"
            )


# ---------------------------------------------------------------------------
# Level 4: interactive gcloud auth
# ---------------------------------------------------------------------------


class TestLevel4InteractiveAuth:
    """Fallback to ee.Authenticate + ee.Initialize."""

    def test_success_with_interactive_auth(self):
        setup_gee = _import_setup_gee()

        env = {"GEE_PROJECT": "interactive-project"}

        with (
            patch.dict(os.environ, env, clear=True),
            patch("geostars.gee.mcp.server.auth.os.path.exists", return_value=False),
            patch(
                "geostars.gee.mcp.server.auth.os.path.abspath",
                return_value="/nonexistent/gee-key.json",
            ),
            patch("geostars.gee.mcp.server.auth.ee") as mock_ee,
        ):
            # Make level 3 fail so we fall through to level 4
            mock_ee.Initialize.side_effect = [
                Exception("no default creds"),
                None,  # second call (after Authenticate) succeeds
            ]
            setup_gee()

            mock_ee.Authenticate.assert_called_once_with(auth_mode="gcloud")
            assert mock_ee.Initialize.call_count == 2

    def test_all_methods_fail_raises_runtime_error(self):
        setup_gee = _import_setup_gee()

        env = {"GEE_PROJECT": "doomed-project"}

        with (
            patch.dict(os.environ, env, clear=True),
            patch("geostars.gee.mcp.server.auth.os.path.exists", return_value=False),
            patch(
                "geostars.gee.mcp.server.auth.os.path.abspath",
                return_value="/nonexistent/gee-key.json",
            ),
            patch("geostars.gee.mcp.server.auth.ee") as mock_ee,
        ):
            mock_ee.Initialize.side_effect = Exception("nope")
            mock_ee.Authenticate.side_effect = Exception("also nope")

            with pytest.raises(
                RuntimeError, match="All GEE authentication methods failed"
            ):
                setup_gee()

    def test_no_project_no_keyfile_raises(self):
        setup_gee = _import_setup_gee()

        with (
            patch.dict(os.environ, {}, clear=True),
            patch("geostars.gee.mcp.server.auth.os.path.exists", return_value=False),
            patch(
                "geostars.gee.mcp.server.auth.os.path.abspath",
                return_value="/nonexistent/gee-key.json",
            ),
            patch("geostars.gee.mcp.server.auth.ee"),
        ):
            with pytest.raises(RuntimeError, match="GEE_PROJECT is not set"):
                setup_gee()
