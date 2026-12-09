"""STARS extension plugin for GeoSTARS (Earth observation)."""

import logging
import uuid
from datetime import datetime, timezone

from geostars.validation.utils import extract_mermaid, run_pipeline

logger = logging.getLogger(__name__)


def _emit_span(component: str, status: str) -> None:
    """Buffer a validation span for the WebSocket exporter."""
    try:
        from stars.exfiltration.span_queue import (  # pylint: disable=import-outside-toplevel
            buffer_span,
        )

        buffer_span(
            {
                "name": f"validation_{component}",
                "attributes": {
                    "component": component,
                    "status": status,
                },
            }
        )
    except ImportError:
        pass  # STARS not installed (standalone geostars)


async def run_geostars_validation(
    response_text: str,
    user_input_text: str,
) -> dict:
    """Run the GeoSTARS ValidationPipeline on a GEE response.

    Parameters
    ----------
    response_text : str
        The full text response from the GEE agent.
    user_input_text : str
        The original user question.

    Returns
    -------
    dict
        Serialised ValidationPipelineResult.
    """
    graph_raw = extract_mermaid(response_text)
    question_id = str(uuid.uuid4())
    result = await run_pipeline(
        question_id,
        user_input_text,
        graph_raw,
        response_text=response_text,
        on_step=_emit_span,
    )

    data = result.to_dict()
    data["timestamp"] = datetime.now(tz=timezone.utc).isoformat()
    return data


def get_contributions(model="", glados=False):
    """Return agents and validation hooks for the STARS conductor."""
    from stars.extensions import (  # pylint: disable=import-outside-toplevel
        ExtensionContributions,
        ValidationHook,
    )

    from .gee.loop import (  # pylint: disable=import-outside-toplevel
        create_geostars_refinement_loop,
    )

    agents = [create_geostars_refinement_loop(model=model)]
    hooks = [
        ValidationHook(
            name="GeoSTARS Pipeline",
            trigger_agents={"geostars_gee"},
            run=run_geostars_validation,
        ),
    ]
    return ExtensionContributions(agents=agents, validation_hooks=hooks)
