"""Shared utilities for the validation pipeline."""

from __future__ import annotations

import re

from .models import ValidationPipelineResult

_MERMAID_RE = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL)


def extract_mermaid(text: str) -> str | None:
    """Extract the first Mermaid code-fence from *text*."""
    match = _MERMAID_RE.search(text)
    return match.group(1).strip() if match else None


async def run_pipeline(
    question_id: str,
    question: str,
    graph_raw: str | None,
    *,
    response_text: str | None = None,
    on_step=None,
) -> ValidationPipelineResult:
    """Open a GEEMCPClient and run the ValidationPipeline."""
    from geostars.gee.mcp.client import (  # pylint: disable=import-outside-toplevel
        GEEMCPClient,
    )

    from .pipeline import (  # pylint: disable=import-outside-toplevel
        ValidationPipeline,
    )

    async with GEEMCPClient() as gee:
        pipeline = ValidationPipeline.default(
            gee_metadata_fn=gee.get_metadata,
            gee_availability_fn=gee.check_availability,
            skip_replication=True,
            on_step=on_step,
        )
        return await pipeline.run(
            question_id=question_id,
            question=question,
            graph_raw=graph_raw,
            response_text=response_text,
        )
