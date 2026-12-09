"""GeoSTARS refinement loop: GEE agent + validation evaluator."""

import logging

from google.adk.agents import Agent, LoopAgent
from google.adk.tools import FunctionTool, ToolContext

logger = logging.getLogger(__name__)


async def validate_gee_response(
    tool_context: ToolContext,
) -> dict:
    """Run the validation pipeline on the current GEE response."""
    from geostars.validation.utils import (  # pylint: disable=import-outside-toplevel
        extract_mermaid,
        run_pipeline,
    )

    response = tool_context.state.get("geostars_gee_last_response", "")
    question = tool_context.state.get("original_user_query", "")

    if not (  # pylint: disable=superfluous-parens
        graph_raw := extract_mermaid(response)
    ):
        tool_context.state["validation_findings"] = (
            "No Mermaid graph found in GEE response."
        )
        return {
            "overall_status": "skip",
            "findings": "No Mermaid graph found.",
        }

    try:  # pylint: disable=too-many-try-statements
        result = await run_pipeline("refinement", question, graph_raw)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("Validation in loop failed: %s", exc)
        tool_context.state["validation_findings"] = f"Validation error: {exc}"
        return {
            "overall_status": "skip",
            "findings": f"Validation error: {exc}",
        }

    findings_text = result.summary()
    tool_context.state["validation_findings"] = findings_text
    return {
        "overall_status": result.overall_status.value,
        "findings": findings_text,
    }


def exit_loop(tool_context: ToolContext) -> dict:
    """Signal the refinement loop to stop."""
    tool_context.actions.escalate = True
    return {"status": "refinement_complete"}


_EVALUATOR_INSTRUCTION = """\
You are a validation evaluator for GEE analysis pipelines.

1. Call `validate_gee_response` to run the validation pipeline.
2. Review the returned `overall_status` and `findings`.
3. If `overall_status` is "pass" or "warn", call `exit_loop`
   to accept the response.
4. If `overall_status` is "fail", write specific correction
   instructions into state key `refinement_feedback` describing
   what the GEE agent should fix, then end your turn (do NOT
   call exit_loop).
"""

_DEFAULT_LLM = "gemini-2.5-flash"


def create_geostars_refinement_loop(
    model: str = _DEFAULT_LLM,
) -> LoopAgent:
    """Build a LoopAgent wrapping GEE agent + evaluator.

    Parameters
    ----------
    model : str
        LLM model identifier for the evaluator agent.

    Each call creates fresh agent instances so the loop can be
    instantiated more than once without hitting ADK's
    "already has a parent" error.
    """
    from geostars.gee.agents.geostars_gee import (  # pylint: disable=import-outside-toplevel
        AGENT_INSTRUCTION,
        _mcp_toolset,
    )

    geostars_agent = Agent(
        model=model,
        name="geostars_gee",
        instruction=AGENT_INSTRUCTION,
        tools=[_mcp_toolset()],
        output_key="geostars_gee_last_response",
    )

    evaluator = Agent(
        name="geostars_evaluator",
        model=model,
        instruction=_EVALUATOR_INSTRUCTION,
        tools=[
            FunctionTool(validate_gee_response),
            FunctionTool(exit_loop),
        ],
        output_key="evaluator_last_response",
    )

    return LoopAgent(
        name="geostars_refinement_loop",
        description=(
            "Iterative GEE analysis with automatic "
            "validation and self-correction. Delegates to "
            "the GeoSTARS GEE agent for Earth Engine "
            "queries and validates results, retrying up "
            "to 3 times on failure."
        ),
        sub_agents=[geostars_agent, evaluator],
        max_iterations=3,
    )
