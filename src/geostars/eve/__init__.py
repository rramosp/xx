"""GeoSTARS EVE (Earth Virtual Expert) package.

Provides an MCP server and ADK agent for querying the EVE RAG API,
listing collections, and checking service health.
"""

import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


def setup_eve() -> dict[str, str | None]:
    """Read EVE credentials from the environment.

    Looks for ``EVE_EMAIL``, ``EVE_PASSWORD``, and (optionally)
    ``EVE_BASE_URL``.  Returns a dict with these values for
    downstream use by the MCP server helpers.

    Returns:
        Dictionary with keys ``email``, ``password``, ``base_url``.
    """
    email = os.getenv("EVE_EMAIL")
    password = os.getenv("EVE_PASSWORD")
    base_url = os.getenv("EVE_BASE_URL")

    if not email or not password:
        logger.warning(
            "EVE_EMAIL and/or EVE_PASSWORD not set. "
            "EVE tools requiring authentication will fail."
        )

    return {
        "email": email,
        "password": password,
        "base_url": base_url,
    }


__all__ = ["setup_eve"]
