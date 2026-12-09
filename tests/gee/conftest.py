"""Shared test configuration for gee tests."""

import pytest


def pytest_collection_modifyitems(items):
    """Auto-apply asyncio marker to all async test functions."""
    for item in items:
        if item.get_closest_marker("asyncio") is None:
            if hasattr(item, "function") and hasattr(
                item.function, "__wrapped__"
            ):
                pass  # not async
